# 机制图

README 里的两张图在这里，各有浅色和深色两版。

| 文件 | 内容 |
|---|---|
| `loop_light.png` `loop_dark.png` | 世界每年如何转一圈。README 显示用 |
| `curves_light.png` `curves_dark.png` | 同一起点，三种增长机制。README 显示用 |
| `*.svg` | 同样四张图的矢量版。文字保留为可编辑的文本，字体子集已嵌入 |
| `scene.json` | 两张图里每个对象的坐标、编号和两套配色 |
| `curve_data.csv` | 三条曲线逐年的数值 |
| `model_parameters.json` | 曲线用的参数和公式 |
| `source/build_figures.py` | 生成脚本。图形和曲线都由它画出 |
| `promo_poster.jpg` | 宣传片封面，取自宣传片 64–73 秒的四个画面。不由上面的脚本生成 |

## 这两张图是什么，不是什么

- 它们是机制设计图，不表示引擎已经实现、标定或验证。
- 曲线图用的是简化式和举例的参数，反超的年份不是预测。公式见 [../systems.md](../systems.md) 的“示意曲线用的简化式”。

## 重新生成

```
pip install -r source/requirements.txt
COMIC_FONT_DIR=/放有 Comic.TTF 和 Comicbd.TTF 的目录 python source/build_figures.py
```

- 英文、数字和公式用 Comic Sans MS，中文用 Noto Serif CJK SC（思源宋体）。两套字体要先装在本机。
- 脚本会覆盖本目录下的 PNG、SVG、`scene.json`、`curve_data.csv` 和 `model_parameters.json`，并另外生成 PDF。PDF 没有纳入版本管理。
- 改了模型参数后要重新生成曲线和反超标注，不要只在图上挪动圆点。
