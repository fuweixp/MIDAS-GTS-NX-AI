# TMS 曲面建模与复核

本模块适用于以 ISO-10303-21 STEP 数据保存的面或曲面壳。仅凭 .tms 扩展名无法确认格式。输入坐标、距离、标高和预览弦差均以米为单位，面积以平方米为单位。内部几何使用毫米，输出声明米。所有数据必须已在相同的局部直角坐标系和高程基准下。经纬度、不同投影、不同高程基准需先转换。

## 安装和自测

建议使用独立的 Python 3.12 环境。安装可选依赖后运行合成自测。若没有适配平台的几何库安装包，请改用有对应安装包的 Python 环境。原 GTS 和 FPN 工具无需安装这些依赖。

~~~sh
python -m pip install -r scripts/requirements-tms.txt
python -B -u scripts/tms_test.py
~~~

## 完整示例

以下均为数学构造，不对应实际场地。将各段 JSON 分别保存到仓库外同一个可写目录。在该目录运行以下命令时，将 tms.py 替换为下载包内 scripts/tms.py 的实际路径。输出必须使用新文件名。

### 地形与等高线

保存为 terrain.json。每条等高线按 step 加密后与离散点一起参与平面三角插值，再在矩形格网上拟合三次 B 样条。等高线参与采样，不强制成为三角网约束边。

~~~json
{"kind":"terrain","bounds":[0,0,4,4],"count":[9,9],
 "contours":[{"z":0,"xy":[[0,0],[4,0]],"step":1},
             {"z":1,"xy":[[0,4],[4,4]],"step":1}]}
~~~

~~~sh
python tms.py build terrain.json -o terrain.tms
python tms.py check terrain.tms
~~~

bounds 顺序为最小 X、最小 Y、最大 X、最大 Y。count 为两个方向的采样点数，均至少为四。散点可使用 points 三列数组或 csv 字段指向无表头、逗号分隔的 XYZ 文件，路径相对 JSON。相同平面点出现冲突标高会报错。超出凸包默认停止。指定 "extend":"nearest" 可向外围延伸最近点高程，需复核边缘平台及陡变。sigma 是高斯平滑标准差，以网格间距为单位。平滑后需回查原始控制点。

### 地层分界面与已有曲面修改

保存为 layer.json。source 指定已有曲面，range 限定竖向求交范围。示例沿竖向偏移得到下层面，只用于验证流程。实际应使用独立地层控制点建面，不能以统一厚度替代勘察依据。

~~~json
{"kind":"terrain","source":"terrain.tms","range":[-2,2],
 "bounds":[0,0,4,4],"count":[9,9],"offset":-2}
~~~

~~~sh
python tms.py build layer.json -o layer.tms
python tms.py section terrain.tms layer.tms
~~~

逐层检查相交线及顶点，还要核对同位置的标高顺序、最小厚度和边缘覆盖。无交线不能证明分层正确。切割面覆盖范围应跨过待切实体边界，随后在原生软件中切割并核对体积。工具不生成最终分层实体。source 路径采用重新采样与拟合，矩形区域需处处可取单一高程，不保留原裁剪孔、精确折线或多值洞壁。

### 道路、平台及边坡

保存为 grading.json。按数组顺序执行，后项可覆盖前项。道路使用折线中心线与全宽，平台和边坡使用矩形范围。blend 是区域外的平滑过渡宽度。目标标高为 z + gx × (X − Xmin) + gy × (Y − Ymin)，坡度为无量纲比值。平台及道路均可指定坡度。

~~~json
{"kind":"terrain","source":"terrain.tms","range":[-2,2],
 "bounds":[0,0,4,4],"count":[17,17],
 "edits":[{"kind":"road","xy":[[0,2],[4,2]],"width":1,"z":0.5,"blend":0.5},
          {"kind":"slope","box":[1,0,3,1],"gx":0.1,"z":0,"blend":0.5},
          {"kind":"pad","box":[1,1,3,3],"z":0.5,"blend":0.5}]}
~~~

~~~sh
python tms.py build grading.json -o grading.tms
~~~

加密坡脚、坡顶和转弯处的采样。比较不同 count 下的横断面、纵坡和平台内高差。样条可能在采样点之间超调。严格平面采用下一节的独立面，并在原生软件处理拼接。

### 承台加载面和裁剪

保存为 load.json。polygon 为顺序排列的简单多边形，可使用旋转后的坐标。平面只表示几何范围，不自动施加压力。

~~~json
{"kind":"plane","polygon":[[1,1],[3,1],[3,3],[1,3]],"z":0.5}
~~~

保存为 clip.json。使用竖直棱柱裁剪，low 和 high 要覆盖目标高程范围。

~~~json
{"polygon":[[1,1],[3,1],[3,3],[1,3]],"low":-2,"high":2}
~~~

~~~sh
python tms.py build load.json -o load.tms
python tms.py clip terrain.tms clip.json -o cut.tms
python tms.py section terrain.tms load.tms
python tms.py overlap load.tms load.tms
~~~

自交叠演示的面积应为 4 平方米。实际使用时第二个参数换成单独导出的承台顶面。overlap 检查三维共面交集，不能代替投影面积。没有共同面时会停止。比较载荷面、共面部分的面积与形心，再核实方向和合力。check 返回面数、边界环数、面积和形心。边界环闭合不表示曲面壳封闭成实体。

### 交互预览与三角网质量

~~~sh
python tms.py view grading.tms layer.tms load.tms -o view.html --tol 0.02 --simplify
~~~

浏览器离线打开 HTML，可以旋转、缩放、通过图例隐藏曲面。颜色代表三角形质量 Q = 4√3 × 面积 / 三边平方和。越接近一越接近等边。启用 simplify 会比较指定弦差的四分之一、二分之一和全值，仅在三角形减少且最小 Q 和低百分位 Q 均未下降时采用粗网。若基准网已有瘦长面片，仍应定位检查。该步骤不会修改曲面或有限元网格。

## 交付边界

导出前检查几何有效性与边界环，写出后复读比较面数、环数、面积和形心。请在 MIDAS GTS NX 中核对实际导入单位、范围、方向、局部标高与切割结果。脚本不读取原生图纸、栅格影像或实体装配。所有真实输入、生成的 STEP、TMS、内嵌坐标的 HTML、终端日志和计划均应保留在私有目录。
