"""Generate diagrams and illustration panels for the COMP9517 concept booklet.

All output is written under docs/cv-9517/assets. Source project files are only read.
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
ASSETS = HERE / "assets"
ASSETS.mkdir(parents=True, exist_ok=True)

REGULAR = r"C:\Windows\Fonts\msyh.ttc"
BOLD = r"C:\Windows\Fonts\msyhbd.ttc"
MONO = r"C:\Windows\Fonts\consola.ttf"

NAVY = "#14233A"
TEAL = "#1E8C7E"
TEAL_DARK = "#14655C"
AMBER = "#D97B29"
GRAY = "#5A6678"
LIGHT_GRAY = "#E7ECF1"
PALE = "#F4F8FA"
WHITE = "#FFFFFF"


def font(size: int, bold: bool = False, mono: bool = False) -> ImageFont.FreeTypeFont:
    path = MONO if mono else (BOLD if bold else REGULAR)
    return ImageFont.truetype(path, size)


def text_size(draw: ImageDraw.ImageDraw, text: str, fnt: ImageFont.FreeTypeFont) -> tuple[int, int]:
    box = draw.textbbox((0, 0), text, font=fnt)
    return box[2] - box[0], box[3] - box[1]


def wrap(draw: ImageDraw.ImageDraw, text: str, fnt: ImageFont.FreeTypeFont, max_width: int) -> list[str]:
    """Very small greedy wrapper that works for Chinese and Latin text."""
    lines: list[str] = []
    current = ""
    for ch in text:
        if ch == "\n":
            lines.append(current)
            current = ""
            continue
        trial = current + ch
        if text_size(draw, trial, fnt)[0] <= max_width or not current:
            current = trial
        else:
            lines.append(current)
            current = ch
    if current:
        lines.append(current)
    return lines


def center_text(draw: ImageDraw.ImageDraw, xy: tuple[int, int], text: str, fnt: ImageFont.FreeTypeFont, fill: str) -> None:
    w, h = text_size(draw, text, fnt)
    draw.text((xy[0] - w / 2, xy[1] - h / 2), text, font=fnt, fill=fill)


def draw_arrow(draw: ImageDraw.ImageDraw, start: tuple[float, float], end: tuple[float, float],
               fill: str = NAVY, width: int = 6, head: int = 18) -> None:
    draw.line([start, end], fill=fill, width=width)
    dx, dy = end[0] - start[0], end[1] - start[1]
    if abs(dx) + abs(dy) < 1:
        return
    ang = np.arctan2(dy, dx)
    left = (end[0] - head * np.cos(ang - np.pi / 7), end[1] - head * np.sin(ang - np.pi / 7))
    right = (end[0] - head * np.cos(ang + np.pi / 7), end[1] - head * np.sin(ang + np.pi / 7))
    draw.polygon([end, left, right], fill=fill)


def status_color(status: str) -> str:
    return {"direct": TEAL, "related": AMBER, "course": GRAY}[status]


def make_cover() -> None:
    source = Image.open(ROOT / "05_render/preview/two_act_loop_v06/clip/f0089.png").convert("RGB")
    source = ImageOps.fit(source, (1920, 1080), method=Image.Resampling.LANCZOS)
    rgba = source.convert("RGBA")
    overlay = Image.new("RGBA", rgba.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    for y in range(700, 1080):
        alpha = int(170 * ((y - 700) / 380) ** 1.3)
        od.line([(0, y), (1920, y)], fill=(9, 16, 27, alpha))
    rgba = Image.alpha_composite(rgba, overlay).convert("RGB")
    d = ImageDraw.Draw(rgba)
    d.text((72, 958), "雪椿 · 枫林与月下道场  V0.6", font=font(40, bold=True), fill=WHITE)
    d.text((72, 1018), "480 帧 · 16 秒 · 30 fps · 1080p / 720p / 4K", font=font(28), fill=(220, 231, 240))
    rgba.save(ASSETS / "cover_still.jpg", quality=93, optimize=True)


def make_course_map() -> None:
    W, H = 2400, 1620
    img = Image.new("RGB", (W, H), "#FBFCFD")
    d = ImageDraw.Draw(img)

    d.text((94, 64), "COMP9517 主题主干与项目连线", font=font(60, bold=True), fill=NAVY)
    d.text((98, 142), "按 2026 T2 公开课程主题整理；状态说明见页脚", font=font(28), fill=GRAY)

    cards = [
        ("01", "图像形成", "Image Formation", "week 1", "直接使用", "2.5D 投影 · 相机 · 色彩", "direct"),
        ("02", "图像处理", "Image Processing", "week 2", "直接使用", "掩膜 · 模糊 · 边缘 · 降噪", "direct"),
        ("03", "特征表示", "Feature Representation", "week 3", "间接相关", "配准 / 匹配概念", "related"),
        ("04", "模式识别", "Pattern Recognition", "week 4", "课程知识", "分类与评价视角", "course"),
        ("05", "图像分割", "Image Segmentation", "week 5", "直接使用", "SAM / MediaPipe · alpha", "direct"),
        ("06", "深度学习 I", "Deep Learning I", "week 7", "推理使用", "预训练 ONNX 推理", "direct"),
        ("07", "深度学习 II", "Deep Learning II", "week 8", "间接相关", "检测 / 分割 / 扩散参考", "related"),
        ("08", "运动与跟踪", "Motion Tracking", "week 9", "间接相关", "已知相机运动 vs 估计", "related"),
        ("09", "应用与世界模型", "Applications / World Models", "week 10", "间接相关", "评估 · 一致性 · 边界", "related"),
    ]
    left, top = 92, 232
    cw, ch, gapx, gapy = 708, 360, 34, 34
    for i, (num, zh, en, week, status_label, project, status) in enumerate(cards):
        row, col = divmod(i, 3)
        x = left + col * (cw + gapx)
        y = top + row * (ch + gapy)
        color = status_color(status)
        d.rounded_rectangle([x, y, x + cw, y + ch], radius=22, fill=WHITE, outline=color, width=4)
        d.rounded_rectangle([x, y, x + cw, y + 16], radius=8, fill=color)
        d.text((x + 28, y + 32), num, font=font(28, bold=True, mono=True), fill=color)
        d.text((x + 28, y + 76), zh, font=font(46, bold=True), fill=NAVY)
        d.text((x + 28, y + 142), en, font=font(27), fill=GRAY)
        d.text((x + 28, y + 188), week.upper(), font=font(22, mono=True), fill=(151, 164, 180))
        d.text((x + 28, y + 240), status_label, font=font(26, bold=True), fill=color)
        d.text((x + 28, y + 292), project, font=font(28), fill=NAVY)
    d.text((94, 1490), "青绿：直接使用    橙色：间接相关    灰色：课程知识（成片未直接使用）", font=font(28), fill=GRAY)
    d.text((94, 1542), "Week 6 用于项目推进 / 概念复盘；具体周次与内容以当学期 ECOS、WebCMS3 为准。", font=font(22), fill=(129, 143, 160))
    img.save(ASSETS / "fig_course_map.png", optimize=True)


def pipeline_card(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], num: str, title: str,
                  body: str, color: str, fill: str = WHITE) -> None:
    x1, y1, x2, y2 = box
    draw.rounded_rectangle(box, radius=22, fill=fill, outline=color, width=4)
    draw.text((x1 + 24, y1 + 22), num, font=font(24, bold=True, mono=True), fill=color)
    draw.text((x1 + 24, y1 + 60), title, font=font(38, bold=True), fill=NAVY)
    fnt = font(25)
    lines = wrap(draw, body, fnt, (x2 - x1) - 50)
    for j, line in enumerate(lines[:3]):
        draw.text((x1 + 24, y1 + 122 + j * 38), line, font=fnt, fill=GRAY)


def make_pipeline() -> None:
    W, H = 2400, 1360
    img = Image.new("RGB", (W, H), "#FBFCFD")
    d = ImageDraw.Draw(img)
    d.text((92, 58), "雪椿 V0.6：从素材到交付的管线与证据链", font=font(58, bold=True), fill=NAVY)
    d.text((96, 132), "每条阶段通过文件产物、状态文件和校验结果衔接；不是端到端黑盒生成", font=font(28), fill=GRAY)

    cw, ch = 540, 330
    x0, y0, gap = 92, 230, 36
    row2_y = y0 + ch + 100
    top = [
        ("01", "素材输入", "原片 / 指定银发分层素材\n含 alpha、蒙版与纹理", GRAY),
        ("02", "语义分层", "SAM 2.1 Hiera Tiny + MediaPipe\nONNX Runtime DirectML", TEAL),
        ("03", "2.5D 场景", "bpy 投影 + 材质 / 灯光 / 相机\nCycles + OptiX + VDB 火焰", TEAL),
        ("04", "逐帧合成", "OpenCV / NumPy\n投影蒙版 · 分区 · 降噪", TEAL),
    ]
    bottom = [
        ("05", "视频编码", "FFmpeg 9.0.2\nlibx264 / libvpx-vp9", TEAL),
        ("06", "自动校验", "9 阶段 workflow\n帧数 · 首尾帧差 · SHA-256", AMBER),
        ("07", "交付", "1080p / 720p / 4K\nWebM + Web 包", TEAL),
    ]
    for i, (num, title, body, color) in enumerate(top):
        x = x0 + i * (cw + gap)
        pipeline_card(d, (x, y0, x + cw, y0 + ch), num, title, body, color)
        if i < 3:
            draw_arrow(d, (x + cw + 6, y0 + ch // 2), (x + cw + gap - 8, y0 + ch // 2), fill=GRAY, width=5, head=16)
    for i, (num, title, body, color) in enumerate(bottom):
        x = x0 + i * (cw + gap)
        pipeline_card(d, (x, row2_y, x + cw, row2_y + ch), num, title, body, color)
        if i < 2:
            draw_arrow(d, (x + cw + 6, row2_y + ch // 2), (x + cw + gap - 8, row2_y + ch // 2), fill=GRAY, width=5, head=16)
    # Wrap the flow from card 04 back to card 05 on the next row.
    right_x = x0 + 3 * (cw + gap) + cw // 2
    left_x = x0 + cw // 2
    mid_y = y0 + ch + 50
    d.line([(right_x, y0 + ch), (right_x, mid_y)], fill=GRAY, width=5)
    d.line([(right_x, mid_y), (left_x, mid_y)], fill=GRAY, width=5)
    draw_arrow(d, (left_x, mid_y), (left_x, row2_y - 12), fill=GRAY, width=5, head=16)
    # dashed upstream reference
    dashed = (x0 + 2 * (cw + gap), 172, x0 + 4 * cw + 3 * gap, 214)
    d.rounded_rectangle(dashed, radius=12, fill="#FFF7EA", outline=AMBER, width=3)
    d.text((dashed[0] + 16, dashed[1] + 10), "前期参考（不进入最终帧）：GPT 内置 ImageGen / 本地 SD-Turbo", font=font(24), fill=AMBER)
    # evidence legend
    d.text((94, 1174), "证据链：阶段状态 → 日志 → checks.json / uhd/checks.json → release.json（SHA-256）→ 人工验收门", font=font(26), fill=GRAY)
    d.text((94, 1234), "人工门：Wallpaper Engine 实机导入、连续循环、桌面显示与 GPU / 显存占用（当前没有项目内实测记录）", font=font(22), fill=(129, 143, 160))
    img.save(ASSETS / "fig_pipeline.png", optimize=True)


def make_pinhole() -> None:
    W, H = 2400, 1360
    img = Image.new("RGB", (W, H), "#FBFCFD")
    d = ImageDraw.Draw(img, "RGBA")
    d.text((92, 56), "针孔投影与 2.5D 分层：为什么相机运动会带来视差", font=font(56, bold=True), fill=NAVY)
    d.text((96, 130), "左：透视投影的几何关系    右：同一相机运动下，不同深度层位移量不同", font=font(28), fill=GRAY)

    # Left panel: pinhole geometry
    ox, oy = 145, 270
    # image plane
    axis_y = 780
    cam_x = 640
    image_x = 350
    object_x = 1110
    d.line([(170, axis_y), (1160, axis_y)], fill=(155, 166, 180), width=3)
    d.line([(image_x, 380), (image_x, 1100)], fill=NAVY, width=7)
    d.line([(cam_x - 22, axis_y - 32), (cam_x + 22, axis_y + 32)], fill=NAVY, width=5)
    # 3d point / ray
    object_top = (object_x, 480)
    image_top = (image_x, axis_y + (axis_y - object_top[1]) * (cam_x - image_x) / (object_x - cam_x))
    d.line([object_top, (cam_x, axis_y), image_top], fill=TEAL, width=5)
    d.ellipse([object_top[0] - 12, object_top[1] - 12, object_top[0] + 12, object_top[1] + 12], fill=TEAL)
    d.ellipse([image_top[0] - 10, image_top[1] - 10, image_top[0] + 10, image_top[1] + 10], fill=AMBER)
    d.line([(object_x, axis_y), object_top], fill=NAVY, width=8)
    d.line([(image_x, axis_y), image_top], fill=NAVY, width=8)
    d.text((image_x + 46, axis_y + 48), "f", font=font(46, bold=True), fill=NAVY)
    d.text((cam_x + 164, axis_y + 48), "Z", font=font(46, bold=True), fill=NAVY)
    d.text((object_x + 30, 456), "P(X,Z)", font=font(34), fill=NAVY)
    d.text((image_x + 30, image_top[1] + 20), "p(u,v)", font=font(30), fill=AMBER)
    d.text((image_x - 46, 320), "像平面", font=font(28), fill=GRAY)
    d.text((cam_x - 80, axis_y + 95), "针孔 / 光心", font=font(28), fill=GRAY)
    d.text((220, 1140), "u = f_x · X/Z + c_x", font=font(38, mono=True), fill=TEAL_DARK)
    d.text((220, 1196), "更远的物体在同一平面上成像更小；相机平移时，近处层的像素位移更大。", font=font(26), fill=GRAY)

    # Right panel: layered 2.5D
    x0 = 1330
    d.text((x0, 250), "2.5D：分层深度与相机运动", font=font(40, bold=True), fill=NAVY)
    d.line([(x0, 650), (2320, 650)], fill=(155, 166, 180), width=3)
    # camera marker and movement
    d.rounded_rectangle([x0 + 10, 580, x0 + 150, 720], radius=18, fill=(236, 243, 246), outline=NAVY, width=4)
    d.text((x0 + 37, 626), "相机", font=font(28), fill=NAVY)
    draw_arrow(d, (x0 + 60, 760), (x0 + 260, 760), fill=TEAL, width=5, head=16)
    d.text((x0 + 30, 780), "平移", font=font(26), fill=TEAL_DARK)
    layers = [(1680, "近景", (1680, 440, 1830, 840), "#F0B267"),
              (1930, "中景", (1910, 500, 2070, 850), "#6FB7AA"),
              (2180, "远景", (2140, 560, 2300, 860), "#8CA6C9")]
    for cx, name, rect, col in layers:
        d.rectangle(rect, fill=col)
        d.line([(cx, 900), (cx, 660)], fill=(155, 166, 180), width=2)
        d.text((cx - 50, 910), name, font=font(28), fill=GRAY)
        d.text((cx - 80, 950), f"Z{['1','2','3'][layers.index((cx, name, rect, col))]}", font=font(22, mono=True), fill=(155, 166, 180))
    d.text((x0 + 10, 1045), "深度差 → 相机平移时各层移动量不同（视差）", font=font(27), fill=GRAY)
    d.text((x0 + 10, 1092), "已知相机与层深度，可以直接计算每层的投影；未知时就要靠 SIFT/RANSAC 等估计。", font=font(22), fill=(129, 143, 160))
    d.text((94, 1238), "2.5D 不是“真实 3D 重建”：它用不同深度的图像层近似空间关系，不能自动解决全部遮挡和离线视角。", font=font(26), fill=GRAY)
    img.save(ASSETS / "fig_pinhole.png", optimize=True)


def make_filtering() -> None:
    src = Image.open(ROOT / "05_render/preview/two_act_loop_v06/clip/f0089.png").convert("RGB")
    crop = src.crop((500, 90, 1600, 832)).resize((760, 512), Image.Resampling.LANCZOS)
    gray = np.asarray(crop.convert("L"), dtype=np.float32)

    def sobel(g: np.ndarray) -> np.ndarray:
        p = np.pad(g, 1, mode="edge")
        gx = (-p[:-2, :-2] + p[:-2, 2:] - 2 * p[1:-1, :-2] + 2 * p[1:-1, 2:] - p[2:, :-2] + p[2:, 2:])
        gy = (-p[:-2, :-2] - 2 * p[:-2, 1:-1] - p[:-2, 2:] + p[2:, :-2] + 2 * p[2:, 1:-1] + p[2:, 2:])
        return np.sqrt(gx * gx + gy * gy)

    blurred = crop.filter(ImageFilter.GaussianBlur(4.5))
    grad = sobel(gray)
    p99 = np.percentile(grad, 98.5)
    grad_u8 = np.clip(grad / p99 * 255, 0, 255).astype(np.uint8)
    edge_img = Image.fromarray(grad_u8, mode="L").convert("RGB")
    # Convert the gradient magnitude to a soft edge visualization on a dark background.
    panel3 = ImageOps.colorize(Image.fromarray(grad_u8, mode="L"), black="#0C1622", white="#E7F7F1")
    threshold = 42 if grad.max() >= 42 else np.percentile(grad, 90)
    binary = ((grad > threshold) * 255).astype(np.uint8)
    panel4 = ImageOps.colorize(Image.fromarray(binary, mode="L"), black="#0C1622", white="#F4C27A")

    W, H = 2200, 1540
    canvas = Image.new("RGB", (W, H), "#FBFCFD")
    d = ImageDraw.Draw(canvas)
    d.text((90, 60), "同一画面的处理：平滑、梯度与阈值", font=font(56, bold=True), fill=NAVY)
    d.text((94, 134), "读取自项目画面 f0089；处理只用于解释概念，不写入成片", font=font(27), fill=GRAY)
    panels = [(crop, "① 原图"), (blurred, "② 高斯平滑"), (panel3, "③ 梯度幅值"), (panel4, "④ 边缘阈值")]
    xs = [95, 1135]
    ys = [235, 830]
    for i, (im, label) in enumerate(panels):
        x = xs[i % 2]
        y = ys[i // 2]
        canvas.paste(im, (x, y))
        d.rectangle([x, y, x + 760, y + 512], outline=(200, 209, 220), width=3)
        d.rectangle([x, y, x + 300, y + 62], fill=(14, 26, 42))
        d.text((x + 18, y + 14), label, font=font(30, bold=True), fill=WHITE)
    d.text((94, 1430), "Gaussian: suppress noise / fine texture    ·    Sobel-like gradient: respond to intensity change    ·    Threshold: trade recall against false edges", font=font(22), fill=GRAY)
    img = canvas
    img.save(ASSETS / "fig_filtering.png", optimize=True)


def checkerboard(size: tuple[int, int], cell: int = 34) -> Image.Image:
    w, h = size
    board = Image.new("RGB", size, "#E9EDF1")
    d = ImageDraw.Draw(board)
    for y in range(0, h, cell):
        for x in range(0, w, cell):
            if ((x // cell) + (y // cell)) % 2:
                d.rectangle([x, y, x + cell - 1, y + cell - 1], fill="#B6C0CB")
    return board


def make_matte() -> None:
    cast = Image.open(ROOT / "02_processed/dojo_cast_v05/cast.png").convert("RGBA")
    # Crop to a useful portrait-focused area, then display at a common height.
    cast = cast.resize((430, 778), Image.Resampling.LANCZOS)
    board = checkerboard(cast.size)
    overlay = board.convert("RGBA")
    overlay.alpha_composite(cast)
    composite = overlay.convert("RGB")
    alpha = cast.getchannel("A").convert("RGB")
    binary = cast.getchannel("A").point(lambda v: 255 if v >= 128 else 0).convert("RGB")

    W, H = 2080, 1240
    canvas = Image.new("RGB", (W, H), "#FBFCFD")
    d = ImageDraw.Draw(canvas)
    d.text((90, 60), "图像分割与 alpha matte 的区别", font=font(54, bold=True), fill=NAVY)
    d.text((94, 132), "人物层来自项目素材 dojo_cast_v05/cast.png；棋盘格只用于显示透明区域", font=font(27), fill=GRAY)
    panels = [(composite, "① RGBA 人物层"), (alpha, "② alpha 通道（软边）"), (binary, "③ 二值 mask（α ≥ 128）")]
    for i, (im, label) in enumerate(panels):
        x = 100 + i * 670
        y = 260
        canvas.paste(im, (x, y))
        d.rectangle([x, y, x + im.width, y + im.height], outline=(200, 209, 220), width=3)
        d.rectangle([x, y, x + 330, y + 58], fill=(14, 26, 42))
        d.text((x + 16, y + 10), label, font=font(27, bold=True), fill=WHITE)
    d.text((96, 1110), "硬 segmentation 只给出前景/背景；matting 还给半透明像素的覆盖比例，因而更适合发丝、烟雾和运动模糊边缘。", font=font(25), fill=GRAY)
    canvas.save(ASSETS / "fig_matte.png", optimize=True)


def make_loop() -> None:
    src = Image.open(ROOT / "05_render/preview/two_act_loop_v06/overview.png").convert("RGB")
    src = ImageOps.fit(src, (1500, 1125), method=Image.Resampling.LANCZOS)
    src.save(ASSETS / "fig_loop.jpg", quality=93, optimize=True)


def main() -> None:
    make_cover()
    make_course_map()
    make_pipeline()
    make_pinhole()
    make_filtering()
    make_matte()
    make_loop()
    for p in sorted(ASSETS.glob("fig_*.png")) + sorted(ASSETS.glob("fig_*.jpg")) + [ASSETS / "cover_still.jpg"]:
        print(p.name, p.stat().st_size)


if __name__ == "__main__":
    main()
