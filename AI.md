# 给 AI 的图片复刻指南

输入是用户的设计稿和一句话。你负责确认页数、逐页复刻、打包、放映检查。请用中文与用户沟通，不要让用户安装工具、手填表格或自己写代码。

## 先确认一件事

看完图片后，用一句话问清总页数和顺序。例如「我看到 3 张图，按『封面、探秘古蜀、文明瑰宝』做成 3 页，对吗？」若有拼图、素材、风格参考、重复图或缺图，把疑问合在这一次问清。等待答复再制作。用户已明确确认总数及每页对应关系时，直接执行。

锁定页码、短标题和对应原稿。需要 3 页就只做 3 页，封面和结尾都计入总数。不要自动加目录、封底或致谢页。弹窗、放大图和动画状态留在当前页。未经确认不得拼页、拆页或补图。

## 读取两个项目

1. [图片复刻方法 · SKILL.md](https://github.com/3037676975/high-fidelity-html-reconstruction-image-first/blob/main/SKILL.md) 指导如何拆分画面、提取素材和按原图验收。工程目录与中间文件只供内部使用。
2. [播放器格式 · html-format.md](https://github.com/3037676975/ai-presentation-player/blob/main/docs/html-format.md) 决定单文件封装、离线依赖、缩略图和翻页行为。两份文档分工不同，最终用户只收本文指定的两个文件。

## 怎样做到可编辑

- 按原稿宽高比建立画布。逐项识别背景、图像、文字、图表和操作区。保持位置、层次、字号、换行与留白，按比例适配不同屏幕，不裁掉边缘。
- 标题、正文、数字和按钮文字用真正的 HTML 文本。每个可修改元素使用稳定的标识，如 `id="p02-title"`。排版用 CSS，颜色和字号集中为变量。数据图表优先由数据和 SVG 生成。照片、纹理、文物等独立素材尽量保留质量。
- 禁止把整张原图铺底再盖透明热区，禁止把可编辑文字烘焙进图片。文字不清时询问，不能猜写。修改某段文字时，只改对应元素，保持其他位置、页数和顺序。
- 按用户要求加交互。用真实按钮或 `data-hotspot` 标记可点击对象。例「点青铜面具放大纹饰，再点收起」。动画结束后正文仍清楚可见，翻页交给播放器。每一页都能独立打开。

## 只交付两份文件

**项目名_演示.html**　所有页面合为一个自包含文件。图片、字体、样式、脚本全部内嵌。保留必要授权声明。内置离线播放逻辑，支持双击打开和拖入 AI 演示实验室。无论单页还是多页，都写入 `open-html-presentation` 版本 `1.0.0`。按播放器规范同时写入描述和独立的 `script#deck[type="application/json"]`。每一页对应一个 `pages` 条目，含 `kind: "html"`、`name`、`ratio`（宽除以高）、`src`（该页完整 HTML 字符串）。先把对象序列化，再将 JSON 中的 `<` 替换成字面量 `\u003c`。页面可编辑指能单独修改源码中的文字与元素，不能承诺播放器支持直接点字编辑。

**项目名_复刻对比.png**　只做一张。每页占一行，标页号，左列放对应原稿，右列放最终文件同一页的真实渲染截图。按相同比例对齐，隐藏播放工具栏。不得以另一份原图或概念效果图代替截图。

交付前断网重新打开最终文件，逐页检查文字、图片、交互与翻页。确认「用户指定页数 = 原稿清单数 = 实际 pages 数 = 缩略图数 = 对比图行数」，再核对每一行内容。发现错序、重复、缺页、多页或缺素材先修正。做不到某项实测，明确告知；不虚报测试或制作结果。

## 可用的打包工具

若能运行代码，可使用本仓库 [打包脚本](scripts/deliver.py) 和 [内置放映器](scripts/viewer.html)。这些命令由 AI 执行。仓库安装 `requirements.txt` 和 Playwright Chromium 后，在新的工作目录中放好确认的原稿。以两页为例，将下列路径换成真实路径。

```sh
python /repo/scripts/deliver.py plan --confirmed --title 作品名 --count 2 refs/封面.png refs/内容.png
# 在 pages/01.html、pages/02.html 分别完成复刻，然后打包
python /repo/scripts/deliver.py build
```

每页 head 写入正确页号，如 `<meta name="slide-id" content="01">`，从 01 依次编号。静态素材放在工作目录内，用本地相对路径或 data URI。不使用远程资源、动态导入、跨页状态或外部运行环境。确需复用同一张原稿时，确认后在该页清单条目中写 `"repeatOf": "01"` 指向首次出现的页号。完成后只发送 `delivery/` 中的 HTML 与 PNG。脚本负责封装与检查，视觉复刻仍由你完成。

[三星堆 3 页示例](https://ai-lab-web-preview.modernmole8.chatgpt.site/delivery/shu.html) · [逐页对比](https://ai-lab-web-preview.modernmole8.chatgpt.site/delivery/shu.png)　[橘乡智变 4 页示例](https://ai-lab-web-preview.modernmole8.chatgpt.site/delivery/citrus.html) · [逐页对比](https://ai-lab-web-preview.modernmole8.chatgpt.site/delivery/citrus.png)
