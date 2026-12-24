"""Agent mask proposals, explicit freezing and portrait/1 plan compilation."""
import argparse
import base64
import json
import sqlite3
from contextlib import closing

import numpy as np

import local_grade
import portrait_pipeline as pipeline

PARTS = {"face_skin": "face", "eyes": "eyes", "lips": "lips", "hair": "hair"}
SOURCES = ("automatic", "assisted", "manual")


class OperationError(ValueError):
    def __init__(self, code, field):
        self.detail = {"code": code, "field": field}
        super().__init__(f"{code}: {field}")


def describe_operation(version=1):
    if type(version) is not int or version != 1:
        raise OperationError("unsupported_version", "version")
    low, high = local_grade.RANGES["exposure"]
    return dict(schema="operation/1", id="skin.exposure", version=version,
                target=pipeline.VERSION + ".local",
                parameters=dict(exposure=dict(type="integer", unit="local_grade_step",
                                              min=low, max=high, default=0)),
                requires=list(PARTS), automatic_parts=PARTS.copy(), sources=list(SOURCES),
                scope="face_skin", protect=list(PARTS)[1:], writes_revision=False)


def compile_skin_exposure(base_id, masks, exposure=0, *, version=1):
    """Compile already resolved references. The desk still verifies ownership on load."""
    spec = describe_operation(version)
    if not isinstance(base_id, str) or not base_id.strip():
        raise OperationError("invalid_base", "base_id")
    if not isinstance(masks, dict) or masks.keys() - PARTS.keys():
        raise OperationError("invalid_masks", "masks")
    bounds = spec["parameters"]["exposure"]
    if type(exposure) is not int or not bounds["min"] <= exposure <= bounds["max"]:
        raise OperationError("invalid_value", "exposure")
    ids = {}
    for part in PARTS:
        ref = masks.get(part)
        if not isinstance(ref, dict):
            raise OperationError("missing_mask", part)
        if ref.get("base_id") != base_id:
            raise OperationError("stale_base", part)
        if ref.get("source") not in SOURCES:
            raise OperationError("invalid_source", part)
        selection = ref.get("selection")
        if not pipeline.selection_id(selection):
            raise OperationError("invalid_selection", part)
        if selection in ids.values():
            raise OperationError("duplicate_mask", part)
        ids[part] = selection
    plan = dict(pipeline=pipeline.VERSION, scope=dict(selection=ids["face_skin"]),
                protect=[ids[p] for p in spec["protect"]], limits=dict(max_new_clipped=0),
                steps=[dict(op="local", exposure=exposure, prevent_clipping=True)])
    pipeline.validate(plan)
    return plan


def propose_masks(desk, photo, revision, *, assist=None, replace=None):
    """Return unsaved grids. Explicit replacement skips inference for that part only."""
    assist, replace = _manual_inputs(assist, replace)
    with desk.lock:
        flow = desk.pipeline(photo)
        view = flow.view(flow.current(revision))
        return _propose(desk, flow, view, assist, replace)


def _manual_inputs(assist, replace):
    assist = {} if assist is None else assist
    replace = {} if replace is None else replace
    for group in (assist, replace):
        if (not isinstance(group, dict) or group.keys() - PARTS.keys()
                or not all(pipeline.selection_id(v) for v in group.values())):
            raise OperationError("invalid_selection", "manual")
    if assist.keys() & replace.keys():
        raise OperationError("conflicting_modes", "manual")
    manual = list(assist.values()) + list(replace.values())
    if len(set(manual)) != len(manual):
        raise OperationError("duplicate_mask", "manual")
    return assist, replace


def _propose(desk, flow, view, assist, replace):
    photo, revision = view["id"], view["revision"]
    excluded = desk.exclusion(flow.job(view))
    result = {}
    for part, region in PARTS.items():
        info = {}
        if part in replace:
            grid = desk.selection(photo, replace[part])[1].copy()
            source = "manual"
        else:
            try:
                data = desk.region(dict(id=photo, part=region, mask=view["mask"]))
            except (ValueError, RuntimeError) as exc:
                raise OperationError("detection_failed", part) from exc
            info = data["info"]
            raw = base64.b64decode(data["weights"], validate=True)
            grid = np.frombuffer(raw, np.uint8).reshape(1024, 1024).copy()
            source = "automatic"
            if part in assist:
                combine = np.minimum if part == "face_skin" else np.maximum
                grid = combine(grid, desk.selection(photo, assist[part])[1])
                source = "assisted"
        if excluded is not None:
            grid[excluded] = 0
        if not grid.any():
            raise OperationError("empty_mask", part)
        result[part] = dict(source=source, weights=grid, info=info,
                            manual_id=replace.get(part, assist.get(part)))
    allowed = result["face_skin"]["weights"] > 0
    for part in ("eyes", "lips", "hair"):
        allowed &= result[part]["weights"] == 0
    if not allowed.any():
        raise OperationError("fully_protected", "face_skin")
    return dict(photo=photo, revision=revision, recipe=view["recipe"], masks=result)


def mask_request(desk, data):
    """Inspect exact saved grids or explicitly freeze all proposals in one transaction."""
    import agent_notebook
    import agent_timeline
    action = data["action"]
    allowed = {"inspect": {"selection"}, "freeze": {"assist", "replace"}}
    if action not in allowed or data.keys() - allowed[action] - {"id", "revision", "action"}:
        raise OperationError("invalid_request", "action")
    photo = data["id"]
    with desk.lock:
        flow = desk.pipeline(photo)
        view = flow.view(flow.current(data["revision"]))
        binding = dict(id=photo, revision=view["revision"], recipe=view["recipe"],
                       project=desk.project["id"], runtime=agent_notebook.RUNTIME)
        origin = agent_timeline.snapshot(desk, binding)
        result = dict(binding=binding, origin=origin, protection=view["mask"])
        if action == "inspect":
            if "selection" in data:
                meta, grid = desk.selection(photo, data["selection"])
                result.update(selection=data["selection"], metadata=meta)
            else:
                grid = desk.exclusion(flow.job(view))
                grid = np.zeros((1024, 1024), np.uint8) if grid is None else grid.astype(np.uint8)*255
            return dict(result, weights=base64.b64encode(grid.tobytes()).decode("ascii"))

        assist, replace = _manual_inputs(data.get("assist"), data.get("replace"))
        proposals = _propose(desk, flow, view, assist, replace)["masks"]
        records, refs = [], {}
        for part, item in proposals.items():
            raw = item["weights"].tobytes()
            name = f'Agent {part} {item["source"]}'
            record = desk.selection_record(dict(flow.job(view), name=name,
                weights=base64.b64encode(raw).decode("ascii")))
            records.append(record)
            refs[part] = dict(selection=record[0], base_id=origin, source=item["source"],
                              manual_id=item["manual_id"], model=item["info"].get("model"))
        compile_skin_exposure(origin, refs)
        if origin != agent_timeline.snapshot(desk, binding):
            raise OperationError("stale_base", "origin")
        with closing(sqlite3.connect(desk.db)) as con, con:
            con.executemany("INSERT OR IGNORE INTO selections VALUES(?,?,?,?,?,?)", records)
        return dict(result, masks=refs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--describe", action="store_true", required=True)
    parser.parse_args()
    print(json.dumps(describe_operation(), indent=2))
