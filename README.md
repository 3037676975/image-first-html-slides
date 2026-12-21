# 图片变成可编辑的 HTML 演示

把图片和下面的提示词一起发给能读取 GitHub、生成文件的 AI。核对它给出的页数和顺序后，等它交付。

```text
请按这份指南复刻我发的图片 https://github.com/3037676975/image-first-html-slides/blob/main/AI.md
先确认页数和顺序，只交付一个可编辑、可离线放映的 HTML 和一张原图与实播截图的对比 PNG。
```

**一份 HTML 用来放映，一张 PNG 用来核对。** 标题、文字和数据保留在 HTML 中，可以交给 AI 单独修改。将 HTML 拖入 [AI 演示实验室](https://github.com/3037676975/ai-presentation-player/releases/latest)，也可以用浏览器离线打开。

[官网复制提示词与下载案例](https://ai-lab-web-preview.modernmole8.chatgpt.site/format) · [给 AI 读的完整指南](AI.md)

## 两个实际案例

| 案例 | 演示文件 | 原图与实播截图 |
| --- | --- | --- |
| 三星堆 · 古蜀文明，3 页 | [打开 HTML](https://ai-lab-web-preview.modernmole8.chatgpt.site/delivery/shu.html) | [查看 PNG](https://ai-lab-web-preview.modernmole8.chatgpt.site/delivery/shu.png) |
| 橘乡智变，4 页 | [打开 HTML](https://ai-lab-web-preview.modernmole8.chatgpt.site/delivery/citrus.html) | [查看 PNG](https://ai-lab-web-preview.modernmole8.chatgpt.site/delivery/citrus.png) |

![三星堆的原稿与实际播放画面，按页排列](examples/shu.webp)

![橘乡智变的原稿与实际播放画面，按页排列](examples/citrus.webp)

案例使用播放器已有的分层网页和对应设计稿重新打包、截图。网页中的内容可以通过源码修改。实际还原效果取决于素材清晰度、模型能力和可用工具。

<details>
<summary>项目来源与测试</summary>

本项目沿用[原图优先复刻项目](https://github.com/3037676975/high-fidelity-html-reconstruction-image-first/tree/e0cf03d7ecf38d71b1eb4d05b9cecc8d494e7504)的提取、截图比对和测试工具，采用[播放器 1.0.0 文件规范](https://github.com/3037676975/ai-presentation-player/blob/main/docs/html-format.md)。只处理可信的项目源码。

```sh
python -m pip install -r requirements.txt
python -m playwright install chromium
python -m unittest discover -s tests
# 设置环境变量 CHECK_RENDER=1 也会执行离线截图测试
# 使用已构建的官方播放器验证模拟拖入及逐页放映
python tests/check_player.py /path/to/dist/Player.html /path/to/作品名_演示.html
```

</details>
