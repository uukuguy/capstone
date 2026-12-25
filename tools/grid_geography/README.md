# 全国网架地理资源 · P0-G

**离线浏览**　解压后双击 `atlas/index.html`，也可以单独复制这个 HTML。用地图标记或区域按钮进入北京、河北、辽宁、宁夏、四川、安徽、江西、浙江。切换地形晕渲和卫星合成，滚轮缩放，拖动平移，Esc 返回全国。地图获得焦点时可用方向键、加减键和 Home。全国导航显示参考城市位置，不含厂站、线路和实时状态。预览使用减采样纹理，放大查看原始精度请从下述分块裁剪。

## 交付物与使用边界

全国进入区域会平滑放大，返回时恢复全国视角。跨省直接选取另一个区域时短暂淡入。取消“平滑切换”可直接切换，系统要求减少动态效果时默认关闭过渡。页面内使用预生成的两级视图，未联网读取任何地图服务。

| 路径 | 用途 |
| --- | --- |
| atlas/manifest.json | 全国 CN 加 8 个区域代码，标明经纬范围、源分辨率、导航锚点和摘要 |
| atlas/代码/terrain.json | 三维演示套件的兼容数据，包括高程、卫星纹理、投影和可用的省级参考轮廓、部分城市标注。全国层不绘制行政边界 |
| atlas/代码/relief.jpg | 由真实高程梯度和分层设色生成的阴影图。海陆着色按高程近似，低于海平面的陆地也可能显示为深色 |
| national/index.json | 两层瓦片清单，列出每个文件的 SHA-256 |
| national/60s 和 national/15s | 两档连续区域高程和影像，每档 154 块，每块一个 PNG 和一个 JPEG |
| tools/grid_geography/ | 构建、区域裁剪、线路覆盖和校验工具，附来源清单和依赖版本 |

全国数据覆盖东经 70° 至 140°、北纬 0° 至 55°的连续矩形，含邻近区域和海域。全国层的 15 角秒数据覆盖首批省包以外的地区。八个省级视图额外提供本地参考轮廓、标注和预设相机范围。未提供完整地市边界。此资源用于内部地理定位与推演研发。对外展示应先使用项目审定的地图资源并核对适用范围。

## 取图与投影

瓦片为 EPSG:4326，经度在前，纬度在后。分块以西南角命名，例如 `15s/E105N30.png` 覆盖东经 105° 至 110°、北纬 30° 至 35°。像元以中心取样，第一行在北。15 角秒层每度 240 像元，60 角秒层每度 60 像元。PNG 先转有符号 32 位整型再减 32768，得到米制高程或负水深。源高程取整到米。JPEG 与 PNG 同范围。分块索引是地理分区，不能用作电网连通分区。

区域页面采用以范围中心为原点的等距圆柱近似投影。局部坐标为 `x = (lon - lon0) × kx` 和 `y = (lat - lat0) × ky`，单位 km。使用各自文件内的参数。仅作展示，不用投影长度代替线路台账长度。为满足原 V4 沙盘合同，`hm_b64` 是南起北止、以米为单位的小端 uint16，海平面以下截为 0，纹理仍北朝上。地形夸张只用于显示。全国模型宜按视口取图，沿用统一经纬坐标索引，避免将省图的局部坐标直接叠加。

### 跨省示例

单文件浏览无需 Python。下面的命令在完整包根目录执行，使用 Python 3.12 和工具目录 requirements.txt 列出的依赖。离线环境预先准备对应平台依赖。脚本不发起网络请求。

```sh
python3 tools/grid_geography/verify.py national atlas
python3 tools/grid_geography/atlas.py national corridor.json --bbox 99 29 112 36 --arcsec 15
```

范围按西、南、东、北传入，向外对齐到整像元。输出为含卫星纹理和高程的展示级 terrain JSON。自定义裁剪不附省级边界。需要原分辨率栅格时，调用 `tiles.read_window` 取得有符号高程、影像和实际范围。单次超过 2000 万像元时改用 60 角秒或分窗读取。该限制仅控制一次处理的内存。

后续接网时按站点及线路全部顶点调用 `atlas.footprint`，保留边距。超出覆盖范围会拒绝，禁止截断或伪造位置。用 `grid_extent.line_index` 将线路原码和经纬度路径映射到经过的分块，用 `intersects` 精查视口。跨块设备按原码去重，平行回路保留各自编号。原码、工况、量测和电气连通关系由授权模型管理。本工具不生成业务网架。

## 来源、复算和检查

1. NOAA National Centers for Environmental Information (2022), [ETOPO 2022 15 Arc-Second Global Relief Model](https://doi.org/10.25921/fd45-gt74)，使用地表版 15 及 60 角秒 GeoTIFF，访问日期 2026-12-25。保留来源署名，不用于航行或测绘。
2. NASA Earth Observatory，Reto Stöckli / NASA GSFC，[Blue Marble Next Generation](https://science.nasa.gov/earth/earth-observatory/blue-marble-next-generation/base-map/)，2004 年 8 月历史合成影像。全国使用 2 km 全球图，详细层使用 500 m C1、D1 影像。加工包含裁剪、重编码和缩放。按 [NASA 媒体使用指引](https://www.nasa.gov/nasa-brand-center/images-and-media/)保留署名，未使用 NASA 标志，不表示机构认可。
3. Made with Natural Earth，1:10m Admin 1 和 Populated Places，[公共领域使用说明](https://www.naturalearthdata.com/about/terms-of-use/)。轮廓和地名仅供参考，不代表最新行政资料。访问日期 2026-12-25。

从头重建时将 `sources.json` 中 30 个来源按文件名存入独立的 source 目录。该目录不随包分发。脚本在读取前检查摘要，来源改变需人工复核后更新。使用空输出目录，预留数 GB 内存解码全球影像。

```sh
python3 tools/grid_geography/tiles.py source national-new
python3 tools/grid_geography/atlas.py national-new atlas-new --source source
python3 tools/grid_geography/verify.py national-new atlas-new
```

解压包根目录运行 `shasum -a 256 -c SHA256SUMS.txt` 验证交付文件。校验覆盖两档全部栅格、跨瓦片拼接、九份展示资源和导航锚点。地理覆盖通过不能证明对应网架已授权、已连通或已验证。
