"""Bounded intensity search on one frozen composition. No persistent drafts."""
from retouch_core import check

METRICS=("mean_r","mean_g","mean_b","luma_p50")
MAX_TRIALS=4


def validate_target(target):
    check(isinstance(target,dict) and set(target)=={"metric","delta","tolerance"}
          and target["metric"] in METRICS,"expected metric, delta and tolerance")
    for key,low in (("delta",-255),("tolerance",0)):
        v=target[key]
        check(type(v) in (int,float) and low<=v<=255,"invalid "+key)
    return target


def value(stats,metric):
    if metric=="luma_p50":
        return stats["luma_percentiles"]["50"]
    return stats["mean_rgb"][METRICS.index(metric)]


def compare(plan,steps,render):
    """Start at half strength, then bracket the requested shift using measured pixels."""
    target=validate_target(plan.get("target"))
    delta=target["delta"]
    tolerance=target["tolerance"]
    metric=target["metric"]
    best_error=abs(delta)
    if best_error<=tolerance:
        report,evidence=render(None)
        baseline=value(report["before"],metric)
        return dict(input=plan,baseline=baseline,baseline_sha256=report["baseline_sha256"],
                    goal=baseline+delta,candidates=[],winner=None,winner_plan=None,
                    best_error=best_error,stop="baseline_sufficient",files=evidence["files"])
    winner=None
    candidates=[]
    files={}
    low,high=0.,1.
    strength=.5
    stop="budget"
    baseline=goal=digest=None
    for i in range(1,MAX_TRIALS+1):
        trial=[dict(s,opacity=s["opacity"]*strength) for s in steps]
        report,evidence=render(trial)
        if i==1:
            digest=report["baseline_sha256"]
            baseline=value(report["before"],metric)
            goal=baseline+delta
        check(report["baseline_sha256"]==digest,"baseline changed during comparison")
        actual=value(report["after"],metric)
        error=round(abs(goal-actual),9)
        if not report["passed"]:
            reason="failed_checks"
        elif not report["changed"]:
            reason="unchanged"
        elif error>=best_error:
            reason="no_improvement"
        else:
            reason="improved"
            best_error=error
            winner=i
        names={name:f"c{i}-{name}" for name in evidence["files"]}
        files.update({names[k]:v for k,v in evidence["files"].items()})
        candidates.append(dict(index=i,strength=strength,actual=actual,error=error,
                               reason=reason,metrics=report,box=evidence["box"],evidence=names))
        if best_error<=tolerance:
            stop="target_reached"
            break
        if not report["passed"] or (actual-goal)*delta>=0:
            high=strength
        else:
            low=strength
        if low==high or (i>=2 and winner is None and reason=="no_improvement" and high==1):
            stop="no_improvement" if winner is None else "strength_limit"
            break
        strength=1. if low==.5 and high==1 and i==1 else (low+high)/2
    winning_plan=None
    if winner:
        k=candidates[winner-1]["strength"]
        winning_plan={key:v for key,v in plan.items() if key!="target"}
        winning_plan["steps"]=[dict(s,opacity=s["opacity"]*k) for s in steps]
    return dict(input=plan,baseline=baseline,baseline_sha256=digest,goal=goal,
                candidates=candidates,winner=winner,winner_plan=winning_plan,
                best_error=best_error,stop=stop,files=files)
