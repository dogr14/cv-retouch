# COMP9517 概念篇（第一册）

本目录保存与 UNSW COMP9517 Computer Vision 公开课程主题对齐的概念手册，以及生成它的源代码和图像素材。

## 交付物

- [COMP9517_Concepts_v1.pdf](COMP9517_Concepts_v1.pdf)：31 页，A4；10 个章节（第 0–9 章）、6 张图解、9 个表、附录 A–D 和参考清单。
- [COMP9517_Concepts_v1.docx](COMP9517_Concepts_v1.docx)：可编辑的 Word 源文件，目录页码已经写入。
- [assets/](assets/)：封面画面、课程地图、项目管线、针孔/2.5D、滤波、分割/抠像和循环抽帧。
- `page_map.json`：最终目录页码映射。
- `make_assets.py`、`build_concepts.py`、`book_style.py`、`map_pages.py`：生成脚本。

## 内容结构

1. 第 0 章：课程主线、V0.6 项目基线和证据链。
2. 第 1–2 章：图像形成、相机/透视、2.5D；图像处理、滤波、边缘与形态学。
3. 第 3–5 章：特征与 SIFT/RANSAC、模式识别与评价、图像分割/SAM/alpha matting。
4. 第 6–7 章：深度学习 I/II、检测/分割、ViT/attention、扩散模型与时间一致性。
5. 第 8 章：光流、Lucas–Kanade/Horn–Schunck、Kalman 跟踪。
6. 第 9 章：应用、world models、评价、伦理与权利。
7. 附录 A–D：技术栈/项目索引、公式速查、术语表和下一册实操路线。

每个章节都有“学习目标”“项目连线”（直接使用 / 推理使用 / 间接相关 / 课程知识）和“先答后看”的自测。第 0 章还明确区分了成片路径与前期 ImageGen / SD-Turbo 参考素材。

## 依据与边界

- 章节主题顺序参考 UNSW COMP9517 2026 T2 的公开 Course Outline / Notices 页面及公开可访问的往期课程 outline；具体考核、实验和当学期安排以 ECOS / WebCMS3 为准。
- 项目事实来自当前 V0.6 的文档、环境检查、工作流状态和发布清单。文中的“已校验”不含 Wallpaper Engine 实机占用测试。
- 本资料不是 UNSW 官方教材，也不包含官方 Lab、Group Project 或考试答案。

## 重建方式

环境需要 `python-docx`、`Pillow`、`numpy`、`pypdf`；当前使用 DSH 自带的 Python 运行时。

```powershell
python make_assets.py
python build_concepts.py --pages page_map.none
# 用 Office/Word 将 DOCX 转为 PDF，保存为 assets/first_pass.pdf
python map_pages.py assets/first_pass.pdf
python build_concepts.py --pages page_map.json
# 再次转换为 COMP9517_Concepts_v1.pdf
```

`--pages page_map.none` 只是使用两位占位页码生成第一轮 PDF；第二轮把实测页码写入目录。正文、图表和章节分页在两轮之间保持稳定。

下一册“实操篇”会沿用课堂 Lab + 项目审计的形式：按课程实验风格实现图像处理、SIFT/RANSAC、分类、分割/抠像、推理、光流与项目复现实验。
