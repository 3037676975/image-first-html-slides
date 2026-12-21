# 图片复刻为可编辑 HTML 演示 · 给 AI 的执行指南

**按 1～8 顺序执行。每步都有通过条件，缺证据就回到对应步骤补做。** 不能把草稿、生成成功或浏览器能打开当作验收通过。全程由 AI 操作，用中文沟通。用户只需给图片、确认页序，最终只收一个 HTML 和一张 PNG。

## 1　确认要做的页

先看完所有图片。长图里的多张幻灯片分别计页，排除海报外框、宣传标题、素材和参考示意。先问一句，例如「两张长图里共 4 页，按封面、项目背景、项目创意、产品技术的顺序做，对吗？」一次说清重复、缺页、顺序和看不清的文字。等用户确认，已有明确答复就沿用。

- 只按确认的页数与顺序制作。封面、封底计页，弹窗和动画留在本页。不得自行增删、拆并或补目录。
- 拼图按确认的页面边界无损拆出原稿，保留原像素。模糊小字仅在用户明确授权后按语境补写，记录位置。不得编造数字、署名或事实。

**通过条件**　每页有唯一页码、短标题和对应原稿。下列命令均在独立工作目录执行，路径、标题、数量和文件名须换成实际值。只处理可信源码。先在本仓库安装 `requirements.txt` 中的依赖和 Playwright Chromium。

```sh
python /repo/scripts/deliver.py plan --confirmed --title 作品名 --count 2 refs/封面.png refs/内容.png
```

检查 `plan.json`。用户确认同页重复时，在重复项填 `"repeatOf": "01"` 指向首次出现的页号。

## 2　先读原规范，再列清单

必须实际打开并读完以下文档和其中的素材覆盖、绿底生成、提取规则。链接失效时先找同仓库对应文件或可信副本，不得凭记忆跳过。

- [高保真复刻流程](https://github.com/3037676975/high-fidelity-html-reconstruction-image-first/blob/main/SKILL.md) 决定素材制作与逐项比对方法。中间文件仅供内部验收。
- [播放器文件规范](https://github.com/3037676975/ai-presentation-player/blob/main/docs/html-format.md) 决定导入、独立页面、交互和离线封装。

在生成素材前，按[清单示例](https://github.com/3037676975/high-fidelity-html-reconstruction-image-first/blob/main/examples/coverage_inventory.json)逐页写 `inventory/01.json`、`inventory/02.json` 等。记录 `reference_size`、视口、已知的 DPR。每个 `regions[].items[]` 都要有唯一 `id`、`kind`、`required`、`representation`、原图像素 `bbox`（左、上、右、下，右下不含）和核对要点。

`representation` 选用 `layout-html`、`native-text`、`optional-inline-svg`、`green-source-image` 或 `complete-card-image`。独立照片、图标、标志和重点细节的 `kind` 必须分别写 `photo`、`icon`、`logo`、`detail`，脚本会按全屏区域核对提取图与嵌入图的像素下限。不要改成泛称或标成非必选来规避检查。

**通过条件**　按原稿逐区点数。背景、照片、小图标、徽章、卡片、题字、印章、纹理、文字、数据和交互区逐个有记录。重复元素逐个列出。合成素材内的细节以 `included_in` 指向父项。单独列出实际要生成的位图，复用同一素材只生成一次。

## 3　生成高清素材并逐件提取

- 先按放映尺寸算像素。重点照片、小图标和纹样至少覆盖全屏实际显示尺寸，优先留两倍余量。例，原稿宽 960，放映宽 1920，原图中宽 80 的照片要准备至少 160 个有效像素。裁切、透明边和点击放大也要算进去。
- 将原稿和素材清单交给图像模型，按原构图、光影、色调、质感生成高清纯绿底 `#00FF00` 素材表。分批生成，物件与阴影四周留绿边。复杂卡片保留无字底板，文字单独排。照片、纹理和图案不得拿占位块、通用图标或近似色块代替。
- 原稿只作参考和验收。严禁直接裁原图作成品素材，严禁把原图铺底、切片拼回、放大小截图冒充高清，或用代码、手绘伪造绿底图。确实只有原生文字和简单排版时，清单注明无位图依据，禁止为凑数生成素材。
- 按顺序一次提取全部素材表。`--expected-count` 必须等于独立位图清单数量。以下示例为两张表共 12 件。

```sh
python /repo/scripts/extract_green_source_assets.py --source green_source.png --source green_source_02.png --expected-count 12
```

**通过条件**　打开 `asset_preview.png`，逐件对照 `asset_manifest.json`、`assets/` 原尺寸透明 PNG 和原稿。目视认图后将实际文件名如 `"asset": "asset_003.png"` 填回每个独立位图项，不能按序号盲配。默认嵌入 `assets/` 内的文件。若另行去绿边或优化编码，保留原提取结果，并给对应项增加 `"embedded": "print/asset_003.webp"` 等实际相对路径。嵌入图必须逐页与清单相符。检查边缘、纹理、阴影和有效分辨率。浅色溢绿可用 `--edge-mode strong` 重提。模糊、错图、缺件、粘连、切边或残留文字必须重新生成并复查，不能靠锐化掩盖。

## 4　逐页搭建，保留可编辑文字

在 `pages/01.html` 等文件的 head 写入对应的 `<meta name="slide-id" content="01">`。按原稿坐标和宽高比整体等比适配，完整显示四边。保持元素层级、换行、对齐、留白和照片取景。

- 标题、正文、数字、按钮用可见的真实 DOM 文字和稳定 ID。字体、字号和色值集中管理。数据图表用可修改数据驱动。严禁用透明文字覆盖带字图片。
- **防止标题变色块**　书法字优先用可离线嵌入的字体、实色文字和轻阴影。禁止用文字背景裁切（含 `-webkit-background-clip: text`）、透明字加渐变底或依赖遮罩才能读出的关键文字。检查封面和每页缩小的同款题字。测试替换文字后仍能显示新字。
- 仅添加用户需要的交互，用 `button` 或 `data-hotspot`。翻页交给播放器，避免一次操作翻两页。每页必须能在独立沙箱中初始化。缩略图不自动出声或翻页。

**通过条件**　每页单独打开检查。试改一处标题、一处正文或数字，确认只影响目标元素，再恢复原稿。若另做编辑器，必须实测修改、保存副本与重新打开。

## 5　打包同一个离线文件

按 [打包脚本](scripts/deliver.py) 和 [内置放映器](scripts/viewer.html) 封装。单页、多页都用 `open-html-presentation` 版本 `1.0.0`。同时写入描述 `#html-presentation-manifest` 和独立的 `script#deck[type="application/json"]`。每个 `pages` 条目包含 `kind: "html"`、`name`、`ratio`（宽除以高）、`slideId`、`src`（完整单页 HTML）。先序列化 JSON，再把其中的 `<` 转义为字面量 `\u003c`。

**通过条件**　嵌入字体、图片、样式、脚本、媒体和必要授权声明，不依赖本机路径、联网、外部运行库或前一页状态。遵守播放器页数及体积限制。超限先去重和优化编码，禁止直接压糊小图或删页。

## 6　强制断网双重实测

使用[官方播放器](https://github.com/3037676975/ai-presentation-player)构建的 `dist/Player.html`，在播放器仓库执行 `npm ci`、`python build.py` 可生成。回到作品工作目录运行下列命令。**不带 `--player` 的 build 只写入 `review/draft/`，禁止直接交付。**

```sh
python /repo/scripts/deliver.py build --player /player/dist/Player.html
```

1. 断网打开打包后的 HTML，按每页原稿像素尺寸截图。等待字体和图片加载，隐藏工具栏。按清单核对同尺寸差异图，禁止缩放后再测。
2. 将同一文件导入官方播放器，逐个点缩略图，进入「开始放映」，逐页截取 1920 × 1080 实播画面并检查回翻。另测滚轮、键盘、热点和动画结束状态。用户指定其他放映尺寸时追加实测。
3. 检查本次 `review/run-*/页号/` 中的 `standalone.png`、`preview.png`、`player.png` 和 `comparison.html`、`comparison_diff.png`、`comparison.json`。脚本按 RGB 任一通道差值超过 12 统计变化像素，逐页记录比例，与目视结论分开。用户未指定差异上限时不得自造相似度评分。

**通过条件**　必须留有同一版本的真实截图和检测记录。网页播放器通过仅代表该环境通过，未经 Windows EXE 实测不得宣称已验证桌面版。

## 7　目视验收，失败返工

逐页打开实播原尺寸图，以 100% 检查全页，放大至 200% 看所有小图、图标、笔画边缘、阴影和细线。对照原稿检查质感、色偏、变形、排版漂移、裁边、重叠、缺字、方块、重影和残留底字。再查缩略图、窗口预览和全屏是否一致。不能只看缩小的对比长图。

**通过条件**　按页记录「页码、清单项、问题、修复、复测结论」。图像问题回第 3 步，排版或兼容问题回第 4 步。修复后留存旧版并移开旧 `delivery/`，重新打包、实测全部页面、更新对比图。严禁沿用旧图、跳过失败项或把未经检查的项目写为通过。

## 8　只交付两份文件

核对 **确认页数 = 原稿清单数 = manifest 页数 = deck 页数 = 缩略图数 = 实播截图数 = 对比图行数**。逐行核对页号、标题、内容、顺序。只发送 `delivery/` 中已通过上述检查的两份文件。

- **项目名_演示.html** 可离线双击播放，也可导入 AI 演示实验室。可编辑指源码中可单改文字与元素，勿承诺播放器能直接点字编辑。
- **项目名_复刻对比.png** 每页一行，左原稿，右为本次官方播放器实播截图，标页码、等比对齐、隐藏工具栏。长稿排版需要缩小时，保留内部全分辨率原图供检查。

交付时简短说明测试环境、补写或重绘内容和仍有的差异。无法读取关键规范、缺少必要工具或检查未通过时，先尝试恢复。仍受阻就明确说明缺哪一步和影响，禁止伪造证据、悄悄降级或声称已完成。工程和检查记录留在工作目录。

[三星堆 3 页示例](https://ai-lab-web-preview.modernmole8.chatgpt.site/delivery/shu.html) · [逐页对比](https://ai-lab-web-preview.modernmole8.chatgpt.site/delivery/shu.png)　[橘乡智变 4 页示例](https://ai-lab-web-preview.modernmole8.chatgpt.site/delivery/citrus.html) · [逐页对比](https://ai-lab-web-preview.modernmole8.chatgpt.site/delivery/citrus.png)
