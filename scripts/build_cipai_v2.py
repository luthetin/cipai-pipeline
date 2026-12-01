"""按《水调歌头》范例的版式生成剪映草稿（v2 版式）。

版式常量全部取自范例实测：
  字幕        y=-0.801 scale 1.00
  词谱卡(上)  y=+0.543 scale 0.69   |  例词卡(下) y=-0.285 scale 0.70
  整首词卡    y=+0.144 scale 1.00
  阙卡(上)    y=+0.576 scale 1.00   |  译文卡(下) y=-0.173 scale 1.00
  高亮矩形    金色 #ffd000 alpha 0.49（范例为 materials.shapes）

卡片时间一律锚定到具体台词（按锚点句文字查找），不再按章节估。
所有文字颜色为白色。

用法: python build_cipai_draft.py [草稿名]
"""
import json
import os
import sys
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
# ===== 项目指纹（防跨期同步事故）=====
# 本文件装有【该期专属内容】（卡片锚点／词谱／例词／译文），跨期不可直接覆盖！
# 已发生两次事故：① 只替换词牌名→锚点全是上一期的；② 脚本同步覆盖→23 个锚点失配。
PROJECT = ""   # 本项目词牌名；空串=模板（不做校验）

# 草稿写入依赖 pyJianYingDraft（Apache-2.0），它不在本仓库里。
# 装了就用 pip 那份；没装就去 $CIPAI_VENDOR（默认 <workspace>/vendor/pyjianyingdraft-0.3.0）找。
VENDOR = os.environ.get("CIPAI_VENDOR") or os.environ.get("CIPAI_WORKSPACE", r"C:\cipai\workspace") + r"\vendor"
try:
    import pyJianYingDraft  # noqa: F401
except ImportError:
    sys.path.insert(0, os.path.join(VENDOR, "pyjianyingdraft-0.3.0"))
    sys.path.insert(0, VENDOR)
    try:
        import pyJianYingDraft  # noqa: F401
    except ImportError:
        raise SystemExit(
            "缺少草稿写入依赖 pyJianYingDraft。\n"
            "  装法一：pip install pyjianyingdraft\n"
            "  装法二：把它解压到 " + VENDOR + r"\pyjianyingdraft-0.3.0\（或设 CIPAI_VENDOR 指过去）\n"
        )

from pyJianYingDraft.draft_folder import DraftFolder            # noqa: E402
from pyJianYingDraft.track import TrackSpec, TrackType          # noqa: E402
from pyJianYingDraft.text_segment import (                      # noqa: E402
    TextSegment, TextStyle, TextBackground)
from pyJianYingDraft.segment import ClipSettings                 # noqa: E402
from pyJianYingDraft.time_util import Timerange                  # noqa: E402
from pyJianYingDraft.metadata.text_intro import TextIntro        # noqa: E402
from pyJianYingDraft.metadata.text_outro import TextOutro        # noqa: E402
from pyJianYingDraft.local_materials import VideoMaterial        # noqa: E402
from pyJianYingDraft.video_segment import VideoSegment           # noqa: E402

DRAFTS_ROOT = os.environ.get("JY_DRAFTS") or r"C:\cipai\drafts"
SUBTITLE_JSON = os.path.join(ROOT, "浣溪沙-字幕表.json")
W, H, FPS = 1920, 1077, 30
US = 1_000_000
# 锚点失配记录：改文案后必须复查，见文件末尾的硬关口
MISSING_ANCHORS = []

# ---------- 字体（按 font_test 验证过的写法）----------
FONT_CARD = "C:/Windows/Fonts/STKAITI.TTF"
SY_RESOURCE = "6807743192671195655"
SY_MD5 = "e8b002bff0884028c9f13a9d6eeb03bc"
SY_TITLE = "思源中宋"
SY_CACHE = ("C:/cipai/jycache/effect/"
            f"{SY_RESOURCE}/{SY_MD5}/{SY_TITLE}.TTF")

BG_FILE = os.path.join(ROOT, "bg", "final", "main.jpg")

TEXT_BOX = TextBackground(color="#000000", alpha=0.4, round_radius=0.2)

# ---------- 卡片风格预设（分类分风格，让每类卡片可辨识）----------
# alpha=黑框不透明度  radius=圆角  color=文字色  intro/outro=动画名
# ms=行距  ls=字距  vs=是否竖排
CARD_STYLES = {
    "data":  dict(alpha=0.58, radius=0.16, color="#ffffff",
                  intro="弹入", outro="渐隐", ms=2, ls=0, vs=False),
    "quote": dict(alpha=0.52, radius=0.14, color="#fff3d6",
                  intro="描边填充", outro="渐隐", ms=2, ls=1, vs=False),
    "seal":  dict(alpha=0.62, radius=0.05, color="#ffe8b0",
                  intro="星光闪闪", outro="渐隐", ms=1, ls=9, vs=True),
    "pu":    dict(alpha=0.60, radius=0.10, color="#ffffff",
                  intro="复古打字机", outro="渐隐", ms=3, ls=2, vs=False),
    "verse": dict(alpha=0.60, radius=0.12, color="#ffffff",
                  intro="渐显", outro="渐隐", ms=2, ls=1, vs=False),
    "trans": dict(alpha=0.26, radius=0.12, color="#ededed",
                  intro="渐显", outro="渐隐", ms=2, ls=0, vs=False),
    "full":  dict(alpha=0.52, radius=0.14, color="#ffffff",
                  intro="渐显", outro="渐隐", ms=2, ls=0, vs=False),
    "warn":  dict(alpha=0.66, radius=0.10, color="#ffd9a0",
                  intro="闪动", outro="渐隐", ms=2, ls=1, vs=False),
}
STYLE_DEFAULT = dict(alpha=0.40, radius=0.20, color="#ffffff",
                     intro=None, outro=None, ms=2, ls=0, vs=False)
FOCUS_ALPHA = {'cur': dict(alpha=0.62), 'oth': dict(alpha=0.26)}
# 第1条 bug：放大 1.25 会横向外扩、压到相邻列/相邻槽位的卡。
# 收敛到 1.10，焦点主要靠黑框深浅（0.26 -> 0.62）来立。
FOCUS_SCALE = 1.10

# 词谱卡逐字着色：中=灰  平=暖  仄=冷  （韵）（句）=金
PU_COLORS = {"中": "#c9c9c9", "平": "#ffd9a0", "仄": "#a8d8ff",
             "（": "#ffd166", "）": "#ffd166", "韵": "#ffd166",
             "句": "#ffd166"}


def hex_to_rgb(h):
    h = h.lstrip("#")
    return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0,
            int(h[4:6], 16) / 255.0)


def _anim(cls, name):
    return getattr(cls, name) if name else None


# ---------- 板块标题：动画与装饰线 ----------
TITLE_INTRO = "翻页II"            # 入场动画（营造翻页仪式感）
TITLE_OUTRO = "渐隐"
SINGLE_CARD_LINES = 4            # 单卡时的固定行数（第3条：单卡统一高度）
TITLE_DECO_DY = 0.135            # 装饰线相对标题中心的纵向偏移
TITLE_DECO_W = 620.0             # 装饰线宽（像素）
TITLE_DECO_H = 4.0               # 装饰线高（像素）
TITLE_DECO_COLOR = "#f2e7cf"     # 暖白，比标题略暗
TITLE_DECO_ALPHA = 0.72

CARD_STYLE_OF = {}               # 文本 -> 卡片 spec（供后处理按 range 上色/改字号）
deco_shapes = []                 # 标题装饰线：(st, en, x, y, w, h, color, alpha)
WHITE = (1.0, 1.0, 1.0)

# ---------- 版式常量（范例实测）----------
Y_SUB, S_SUB = -0.801, 1.00
Y_PU, S_PU = +0.543, 0.69       # 词谱卡（上）
Y_LI, S_LI = -0.285, 0.70       # 例词卡（下）
Y_FULL, S_FULL = +0.144, 1.00   # 整首词卡
Y_QUE, S_QUE = +0.576, 1.00     # 阙卡（上）
Y_TRA, S_TRA = -0.173, 1.00     # 译文卡（下）
Y_ANNO, S_ANNO = -0.285, 1.00   # 单张注解卡
Y_HI = +0.55                    # 强调大字卡

# 高亮矩形开关（作者决定不用了；需要时置 True 即可恢复）
USE_HIGHLIGHTS = False

# ---------- 板块标题卡（范例实测）----------
# 字号15 / y=0.0 / 纯白 / 方正启功行楷(剪映预设，本机已缓存) / 每张 2.733334s
# 带黑色描边 0.08 + 阴影，无背景框、无动画
Y_TITLE = 0.0
SIZE_TITLE = 19.0
TITLE_DUR = 2.733334
FONT_TITLE = ("C:/cipai/jycache/"
              "effect/6852190785740214791/6fc51e60d628ca3afb0d3fbdc00f3000/"
              "方正启功行楷.TTF")
TITLE_RESOURCE = "6852190785740214791"
TITLE_MD5 = "6fc51e60d628ca3afb0d3fbdc00f3000"
TITLE_STROKE_W = 0.18

# (标题文字, 锚点句)  —— 锚点取该板块的第一句台词
SECTIONS = [
    ("一.开篇", "填得最多的一个词牌"),
    ("二.词牌名来源", "唐教坊曲名"),
    ("三.别名及其来源", "满院春"),
    ("四.正体词牌格律", "接着是本调的招牌"),
    ("五.常用词牌格律", "别人第一句就押上"),
    ("六.宫调", "两个宋人词集"),
    ("七.情感与风格", "不适合大起大落"),
    ("八.经典作品分析", "一曲新词酒一杯"),
    ("九.片尾", "也装得下乡间"),
]
# 高亮矩形（范例：shape_type 4 圆角矩形）
HI_COLOR = "#ffd000"
HI_ALPHA = 0.49
HI_BORDER = "#CCCCCC"

# 字体度量（由范例 43 个高亮框反推实测）：
#   字号5 缩放0.69 -> 字符宽 19px，行距 38px，框高 15~17.7px
FONT_PX_PER_SIZE = 5.5          # 缩放1.0 时 字号5 -> 27.5px
LINE_FACTOR = 2.0               # 行距 = 2.0 × 字高
BOX_H_FACTOR = 0.85             # 框高 = 0.85 × 字高（细横条，不压邻行）

# ---------- 文本内容 ----------
# ---------- 卡片引擎 v2 数据层（规范：卡片与视觉规范-v2.md）----------

# 槽位表（实测自范例，规范第一节）
SLOT_Y = {
    "top":    +0.723,   # 顶部（论点/小标题）
    "upper":  +0.576,   # 上卡（词谱 / 上阕原文 / 下阕原文）
    "mid_up": +0.338,   # 中上
    "full":   +0.144,   # 整首词卡（报题·通读·总评）
    "lower":  -0.173,   # 下卡（上阕译文）
    "lower2": -0.183,   # 下卡（下阕译文）
    "mid_dn": -0.352,   # 中下
    # 别名横排：4 行等距（spacing 0.38 ≈ 409px，远大于印章框 138px）
    "r1": +0.58, "r2": +0.20, "r3": -0.18, "r4": -0.56,
}
# 左右两列（规范：x = 0 / ±0.443）
COL = {"c": 0.0, "l": -0.443, "r": +0.443}

# 行内高亮标记（隐形，后处理解析后抹掉）——用于「逐句高亮」「结构高亮」
HL_OPEN = "\ue000"
HL_CLOSE = "\ue001"
HL_COLOR_LINE = "#ffd166"      # 逐句高亮：金（黑框上比暖白明显）
HL_COLOR_STRUCT = "#bfe3ff"

# ③ 高亮呼吸感（规范 2.2）：卡片渐显 → 高亮进入 → 保持 → 高亮先退出 → 卡片再渐隐
_BREATHE = 0.30      # 高亮晚进 / 早出各 0.30s
_BREATHE_MIN = 1.20  # 卡片短于此值就不切，避免切出碎段    # 特殊结构：亮青白（规范第三节）
HL_SIZE_LINE = 1.0             # 作者否掉「高亮=变字号」
HL_BOLD = True                 # 改用加粗提高辨识度
# 特殊结构专用标记（规范 2.2）：与逐句高亮区分——只换色，不放大
HL_OPEN_S = "\ue002"
HL_CLOSE_S = "\ue003"

# 平仄谱（《钦定词谱》韩偓体：双调四十二字，上片三句三平韵，下片三句两平韵）
PUZI = ("中仄中平中仄平（韵）\n"
        "中平中仄仄平平（韵）\n"
        "中平中仄仄平平（韵）\n"
        "\n"
        + HL_OPEN_S + "中仄中平平仄仄（句）" + HL_CLOSE_S + "\n"
        + HL_OPEN_S + "中平中仄仄平平（韵）" + HL_CLOSE_S + "\n"
        "中平中仄仄平平（韵）")
PU_HIGHLIGHTS = []


# 韵组配色（规范第三节；韵组数从词谱原文读，一韵到底则全用韵①）
YUN_COLORS = ["#e6c15a", "#7fb3a6", "#d98c7a", "#a79bc8"]

# ---------- 三首例词：整首 / 分阕 / 分阕译文 ----------

YS_TITLE = "浣溪沙\n晏殊\n"
YS_UP = ("一曲新词酒一杯。\n"
         "去年天气旧亭台。\n"
         "夕阳西下几时回。")
YS_DN = ("无可奈何花落去，\n"
         "似曾相识燕归来。\n"
         "小园香径独徘徊。")
YS_FULL = YS_TITLE + "\n" + YS_UP + "\n\n" + YS_DN
YS_UP_TRA = ("听一支新曲，饮一杯酒。\n"
             "天气还是去年的天气，亭台还是旧日的亭台。\n"
             "夕阳又落下去了，什么时候才回来？")
YS_DN_TRA = ("花儿要谢，无可奈何。\n"
             "燕子归来，仿佛似曾相识。\n"
             "我独自在小园的花径上，来回徘徊。")

SS_TITLE = "浣溪沙·游蕲水清泉寺\n苏轼\n"
SS_UP = ("山下兰芽短浸溪。\n"
         "松间沙路净无泥。\n"
         "萧萧暮雨子规啼。")
SS_DN = ("谁道人生无再少，\n"
         "门前流水尚能西。\n"
         "休将白发唱黄鸡。")
SS_FULL = SS_TITLE + "\n" + SS_UP + "\n\n" + SS_DN
SS_UP_TRA = ("山下的兰草嫩芽，短短地浸在溪水里。\n"
             "松林间的沙路，干净得没有泥。\n"
             "傍晚细雨潇潇，杜鹃一声声地啼。")
SS_DN_TRA = ("谁说人生不能再年轻一回？\n"
             "门前的流水，都还能往西流。\n"
             "不要对着白发，去唱那黄鸡催晓的哀歌。")

QG_TITLE = "浣溪沙\n秦观\n"
QG_UP = ("漠漠轻寒上小楼。\n"
         "晓阴无赖似穷秋。\n"
         "淡烟流水画屏幽。")
QG_DN = ("自在飞花轻似梦，\n"
         "无边丝雨细如愁。\n"
         "宝帘闲挂小银钩。")
QG_FULL = QG_TITLE + "\n" + QG_UP + "\n\n" + QG_DN
QG_UP_TRA = ("薄薄的春寒，漫上小楼。\n"
             "清晨天色阴沉得没道理，像深秋一样。\n"
             "淡烟流水映在画屏上，一片清幽。")
QG_DN_TRA = ("自在飘飞的落花，轻得像一场梦。\n"
             "无边无际的雨丝，细得像一缕愁。\n"
             "珍珠帘子闲闲地挂着，挂在小银钩上。")

# 正体例词（韩偓，作平仄谱的对照）
HAN_TITLE = "浣溪沙\n韩偓\n"
HAN_UP = ("宿醉离愁慢髻鬟。\n"
          "六铢衣薄惹轻寒。\n"
          "慵红闷翠掩青鸾。")
HAN_DN = (HL_OPEN_S + "罗袜况兼金菡萏，" + HL_CLOSE_S + "\n"
          + HL_OPEN_S + "雪肌仍是玉琅玕。" + HL_CLOSE_S + "\n"
          "骨香腰细更沈檀。")
HAN_FULL = HAN_TITLE + "\n" + HAN_UP + "\n\n" + HAN_DN

# ---- 变体原文（照抄《钦定词谱》/文献包，未加一字）----
# 格二 薛昭蕴：首句不起韵。文献包**唯一附有平仄谱**的变体。
XUE_PU = ("平仄仄平平仄仄（句）\n"
          "仄平平仄仄平平（韵）\n"
          "仄平平仄仄平平（韵）\n"
          "\n"
          "仄仄平平平仄仄（句）\n"
          "仄平平仄仄平平（韵）\n"
          "仄平平仄仄平平（韵）")
XUE_CI = ("浣溪沙\n薛昭蕴\n\n"
          "红蓼渡头秋正雨。\n"
          "印沙鸥迹自成行。\n"
          "整鬟飘袖野风香。\n"
          "\n"
          "不语含颦深浦里。\n"
          "几回愁煞棹船郎。\n"
          "燕归帆尽水茫茫。")

# 格三 孙光宪：四十四字，后结摊破作三字三句。
# 文献包**未收录此体的平仄谱**，故只给例词、不给谱（不许编）。
SUN_CI = ("浣溪沙\n孙光宪\n\n"
          "风撼芳菲满院香。\n"
          "四帘慵卷日初长。\n"
          "鬓云垂枕响微锽。\n"
          "\n"
          "春梦未成愁寂寂。\n"
          "佳期难会信茫茫。\n"
          "万般心　千点泪　泣兰堂。")


def hl(text, which=None, color=None):
    """把某一行（0 基）用高亮标记包起来；which=None 则整体高亮。"""
    if which is None:
        return HL_OPEN + text + HL_CLOSE
    lines = text.split("\n")
    lines[which] = HL_OPEN + lines[which] + HL_CLOSE
    return "\n".join(lines)

# ---------- 卡片阶段编排（规范 2.x）----------
# 每阶段：enter/exit 用字幕锚点定位；组内卡片**同进同出**（规范 0.1）；
# seq 用于「逐句高亮」——同一张卡切成 N 段，每段只高亮当前那句。
CARD_GROUPS = [
    # ===== 开篇：体量 =====
    dict(id="01_数据823", enter=("填得最多的一个词牌", 0.5),
         exit=("只有五个字", 0.0),
         cards=[dict(slot="mid_dn", col="c", style="data", size=6.0,
                     text="823 首\n两宋所有词调　第一名",
                     ranges=[{"r": [0, 3], "size": 15.0,
                              "color": "#fff2cc"}])]),

    # ===== 词牌名来源：出处 =====
    dict(id="02_名源出处", enter=("只有五个字", 0.2),
         exit=("它不是宋人新造的调子", 0.0),
         cards=[dict(slot="mid_dn", col="c", style="quote", size=5.5,
                     text="《钦定词谱》原话\n" + hl("「唐教坊曲名」"))]),

    # ===== 别名：2×2 印章网格 + 右列出处 =====
    dict(id="03_别名", enter=("第一个是《小庭花》", 0.0),
         exit=("五个：南唐浣溪沙", -0.3),
         cards=[
             dict(slot="r1", col="l", style="seal", size=9.0,
                  focus=("第一个是《小庭花》", "第二个是《满院春》"),
                  text="小庭花"),
             dict(slot="r1", col="r", style="quote", size=5.0,
                  text="张泌：" + hl("「露浓香泛小庭花」")),
             dict(slot="r2", col="l", style="seal", size=9.0,
                  focus=("第二个是《满院春》", "第三个是《醉木犀》"),
                  text="满院春"),
             dict(slot="r2", col="r", style="quote", size=5.0,
                  text="韩淲：" + hl("「芍药酴醾满院春」")),
             dict(slot="r3", col="l", style="seal", size=9.0,
                  focus=("第三个是《醉木犀》", "第四个是《怨啼鹃》"),
                  text="醉木犀"),
             dict(slot="r3", col="r", style="quote", size=5.0,
                  text="韩淲：" + hl("「一曲西风醉木犀」")),
             dict(slot="r4", col="l", style="seal", size=9.0,
                  focus=("第四个是《怨啼鹃》", None),
                  text="怨啼鹃"),
             dict(slot="r4", col="r", style="quote", size=5.0,
                  text="韩淲：" + hl("「一番春事怨啼鹃」")),
         ]),

    dict(id="04_正体词谱", enter=("接着是本调的招牌", 0.3),
         exit=("七绝没有这个规定", 0.0),
         cards=[dict(slot="upper", col="c", style="pu", size=5.0, pu=True,
                     scale=S_PU, text=PUZI),
                dict(slot="lower", col="c", style="verse", size=5.0,
                     scale=S_LI, text=HAN_FULL)]),

    # ===== 常用词牌格律：本体 5 体 =====
    # 窗口收在"报五体"那几句内（原来拖到 334s，会与变体卡抢 mid_* 槽位）
    dict(id="05_五体", enter=("《钦定词谱》一共收了五体", 0.2),
         exit=("第二体是薛昭蕴的", 0.0),
         cards=[dict(slot="mid_up", col="c", style="data", size=5.5,
                     text="钦谱共 5 体\n韩偓 42　薛昭蕴 42　孙光宪 44\n"
                          "顾夐 46　李煜 42（仄韵）")]),

    # ===== 变体一 · 薛昭蕴体：谱＋例词（文献包唯一有谱的变体）=====
    dict(id="05b_变体_薛昭蕴", enter=("第二体是薛昭蕴的", 0.3),
         exit=("第三体是孙光宪的", 0.0),
         cards=[dict(slot="upper", col="c", style="pu", size=5.0, pu=True,
                     text=XUE_PU),
                dict(slot="lower", col="c", style="verse", size=5.0,
                     text=XUE_CI)]),

    # ===== 变体二 · 孙光宪体：44 字，后结摊破三字三句（无谱，只给例词）=====
    dict(id="05c_变体_孙光宪", enter=("第三体是孙光宪的", 0.2),
         exit=("第四体是顾夐的", 0.0),
         cards=[dict(slot="mid_up", col="c", style="verse", size=5.0,
                     text=SUN_CI),
                dict(slot="mid_dn", col="c", style="trans", size=5.0,
                     text="44 字　后结摊破作三字三句")]),

    # ===== 摊破浣溪沙（山花子）=====
    dict(id="06_山花子", enter=("五个：南唐浣溪沙", 0.3),
         exit=("也没有一个衬字", 0.0),
         cards=[dict(slot="mid_up", col="c", style="warn", size=5.5,
                     text="摊破浣溪沙（山花子）\n48 字，上下片各多一个三字句"),
                dict(slot="mid_dn", col="c", style="trans", size=5.0,
                     text="钦谱：" + hl("「不过多三字两结句，移其韵于结句耳」"))]),

    # ===== 浣溪沙慢：警示 =====
    dict(id="07_慢词警示", enter=("还有一个东西叫《浣溪沙慢》", 0.3),
         exit=("两个宋人词集", 0.0),
         cards=[dict(slot="mid_up", col="c", style="warn", size=6.0,
                     text="《浣溪沙慢》93 字\n与 42 字的《浣溪沙》无关")]),

    # ===== 宫调 =====
    dict(id="08_宫调", enter=("两个宋人词集", 0.3),
         exit=("《唱论》是元代的曲论", 0.0),
         cards=[dict(slot="mid_dn", col="c", style="data", size=5.5,
                     text="《金奁集》　黄钟宫\n《张子野词》　中吕宫\n"
                          "（钦谱本身不注宫调）")]),
    dict(id="09_唱论", enter=("《唱论》是元代的曲论", 0.3),
         exit=("读起来是起伏的", 0.0),
         cards=[dict(slot="mid_up", col="c", style="quote", size=5.5,
                     text=hl("黄钟宫宜富贵缠绵") + "\n" +
                          hl("中吕宫宜高下闪赚") + "\n——元·《唱论》")]),

    # ===== 情感与风格：三条论点纵叠（照范例"论点四叠"手法）=====
    dict(id="10_风格三叠", enter=("这个调子不适合大起大落", 0.3),
         exit=("看三首", 0.0),
         cards=[dict(slot="top", col="c", style="data", size=5.0,
                     text="齐言　六句七言"),
                dict(slot="mid_up", col="c", style="data", size=5.0,
                     text="五韵全平　一韵到底"),
                dict(slot="lower", col="c", style="data", size=5.0,
                     text="过片对仗　袭自近体"),
                dict(slot="mid_dn", col="c", style="trans", size=5.0,
                     text="匀整　流丽　从容（从格律推说）")]),

    # ===== 例词一 · 晏殊 =====
    dict(id="11_晏殊_通读", enter=("看三首", 0.6),
         exit=("开头三个七字句", 0.0),
         cards=[dict(slot="full", col="c", style="full", size=5.0,
                     text=YS_FULL)]),
    dict(id="12_晏殊_上阕", enter=("开头三个七字句", 0.0),
         exit=("下片开头，是本调的对仗格位", 0.0),
         cards=[dict(slot="upper", col="c", style="verse", size=5.0,
                     text=YS_UP,
                     seq=[("开头三个七字句", 0.0, -1),
                          ("一曲新词酒一杯", 0.0, 0),
                          ("去年天气旧亭台", 0.0, 1),
                          ("夕阳西下几时回", 0.0, 2)]),
                dict(slot="lower", col="c", style="trans", size=5.0,
                     text=YS_UP_TRA)]),
    dict(id="13_晏殊_下阕", enter=("下片开头，是本调的对仗格位", 0.0),
         exit=("在小园的花径上", 0.0),
         cards=[dict(slot="upper", col="c", style="verse", size=5.0,
                     text=YS_DN,
                     seq=[("下片开头，是本调的对仗格位", 0.0, -1),
                          ("无可奈何花落去", 0.0, 0),
                          ("似曾相识燕归来", 0.0, 1),
                          ("小园香径独徘徊", 0.0, 2)]),
                dict(slot="lower2", col="c", style="trans", size=5.0,
                     text=YS_DN_TRA)]),
    dict(id="14_晏殊_总评", enter=("在小园的花径上", 0.0),
         exit=("这一首的词题本身就是小序", 0.0),
         cards=[dict(slot="full", col="c", style="full", size=5.0,
                     text=YS_FULL)]),

    # ===== 例词二 · 苏轼 =====
    dict(id="15_苏轼_通读", enter=("这一首的词题本身就是小序", 0.2),
         exit=('"山下兰芽短浸溪"', 0.0),
         cards=[dict(slot="full", col="c", style="full", size=5.0,
                     text=SS_FULL)]),
    dict(id="16_苏轼_上阕", enter=('"山下兰芽短浸溪"', 0.0),
         exit=("下片开头对仗", 0.0),
         cards=[dict(slot="upper", col="c", style="verse", size=5.0,
                     text=SS_UP,
                     seq=[('"山下兰芽短浸溪"', 0.0, 0),
                          ('"松间沙路净无泥"', 0.0, 1),
                          ('"萧萧暮雨子规啼"', 0.0, 2)]),
                dict(slot="lower", col="c", style="trans", size=5.0,
                     text=SS_UP_TRA)]),
    dict(id="17_苏轼_下阕", enter=("下片开头对仗", 0.0),
         exit=("这一首写在他被贬黄州的时候", 0.0),
         cards=[dict(slot="upper", col="c", style="verse", size=5.0,
                     text=SS_DN,
                     seq=[("下片开头对仗", 0.0, -1),
                          ('"谁道人生无再少"', 0.0, 0),
                          ('"门前流水尚能西"', 0.0, 1),
                          ('休将白发唱黄鸡', 0.0, 2)]),
                dict(slot="lower2", col="c", style="trans", size=5.0,
                     text=SS_DN_TRA)]),
    dict(id="18_苏轼_总评", enter=("这一首写在他被贬黄州的时候", 0.0),
         exit=("漠漠轻寒上小楼", -0.2),
         cards=[dict(slot="full", col="c", style="full", size=5.0,
                     text=SS_FULL)]),

    # ===== 例词三 · 秦观 =====
    dict(id="19_秦观_通读", enter=("漠漠轻寒上小楼", -0.2),
         exit=('"漠漠轻寒上小楼"', 0.0),
         cards=[dict(slot="full", col="c", style="full", size=5.0,
                     text=QG_FULL)]),
    dict(id="20_秦观_上阕", enter=('"漠漠轻寒上小楼"', 0.0),
         exit=("下片开头，是全宋词最著名的对仗之一", 0.0),
         cards=[dict(slot="upper", col="c", style="verse", size=5.0,
                     text=QG_UP,
                     seq=[('"漠漠轻寒上小楼"', 0.0, 0),
                          ('"晓阴无赖似穷秋"', 0.0, 1),
                          ('"淡烟流水画屏幽"', 0.0, 2)]),
                dict(slot="lower", col="c", style="trans", size=5.0,
                     text=QG_UP_TRA)]),
    dict(id="21_秦观_下阕", enter=("下片开头，是全宋词最著名的对仗之一", 0.0),
         exit=("也装得下乡间", 0.0),
         cards=[dict(slot="upper", col="c", style="verse", size=5.0,
                     text=QG_DN,
                     seq=[("下片开头，是全宋词最著名的对仗之一", 0.0, -1),
                          ('"自在飞花轻似梦"', 0.0, 0),
                          ('"无边丝雨细如愁"', 0.0, 1)]),
                dict(slot="lower2", col="c", style="trans", size=5.0,
                     text=QG_DN_TRA)]),
]

SECTIONS = [
    ("一.开篇", "填得最多的一个词牌"),
    ("二.词牌名来源", "唐教坊曲名"),
    ("三.别名及其来源", "满院春"),
    ("四.正体词牌格律", "接着是本调的招牌"),
    ("五.常用词牌格律", "别人第一句就押上"),
    ("六.宫调", "两个宋人词集"),
    ("七.情感与风格", "不适合大起大落"),
    ("八.经典作品分析", "一曲新词酒一杯"),
    ("九.片尾", "也装得下乡间"),
]


# ---------- 材质类 ----------
class PhotoMaterial(VideoMaterial):
    """图片素材（跳过依赖 pymediainfo 的父类构造器）"""

    def __init__(self, path, width, height, duration=10_800_000_000):
        self.material_id = uuid.uuid4().hex
        self.local_material_id = ""
        self.material_name = os.path.basename(path)
        self.path = path.replace("\\", "/")
        self.duration = duration
        self.width = width
        self.height = height
        self.crop_settings = None
        self.material_type = "photo"

    def export_json(self):
        return {
            "audio_fade": None, "category_id": "", "category_name": "local",
            "check_flag": 63487,
            "crop": {"upper_left_x": 0.0, "upper_left_y": 0.0,
                     "upper_right_x": 1.0, "upper_right_y": 0.0,
                     "lower_left_x": 0.0, "lower_left_y": 1.0,
                     "lower_right_x": 1.0, "lower_right_y": 1.0},
            "crop_ratio": "free", "crop_scale": 1.0, "duration": self.duration,
            "height": self.height, "id": self.material_id,
            "local_material_id": self.local_material_id,
            "material_id": self.material_id, "material_name": self.material_name,
            "media_path": "", "path": self.path, "type": self.material_type,
            "width": self.width,
        }


def make_shape(width_px, height_px):
    """高亮矩形素材 —— 完全对齐范例 shapes 素材的字段"""
    hw, hh = width_px / 2.0, height_px / 2.0
    return {
        "id": str(uuid.uuid4()).upper(),
        "type": "shape",
        "shape_type": 4,
        "roundness": [6.0, 6.0, 6.0, 6.0],
        "custom_points": [hw, hh, hw, -hh, -hw, -hh, -hw, hh],
        "shape_size": [float(width_px), float(height_px)],
        "border_width": 3.0,
        "border_color": HI_BORDER,
        "border_alpha": 1.0,
        "shadow_color": "#000000",
        "shadow_alpha": 0.5,
        "shadow_distance": 10.0,
        "shadow_angle": 45.0,
        "check_flag": 81,
        "name": "rect_item",
        "combo_info": {},
        "custom_points_in": [0.0] * 8,
        "custom_points_out": [0.0] * 8,
        "fill_render_style": {
            "color": {
                "solid": {"color": HI_COLOR},
                "gradient": {"color": [HI_COLOR] * 3,
                             "alpha": [1.0, 1.0, 1.0],
                             "percent": [0.0, 0.5, 1.0], "angle": 0.0},
                "texture": {"path": "", "angle": 0.0, "range": 0,
                            "resource_id": ""},
            },
            "alpha": HI_ALPHA,
        },
    }


# ---------- 版式计算 ----------
def make_deco(width_px, height_px, color="#ffffff", alpha=0.8):
    """装饰用细横线（形状素材）"""
    hw, hh = width_px / 2.0, height_px / 2.0
    return {
        "id": str(uuid.uuid4()).upper(),
        "type": "shape", "shape_type": 4,
        "roundness": [2.0, 2.0, 2.0, 2.0],
        "custom_points": [hw, hh, hw, -hh, -hw, -hh, -hw, hh],
        "shape_size": [float(width_px), float(height_px)],
        "border_width": 0.0, "border_color": color, "border_alpha": 0.0,
        "shadow_color": "#000000", "shadow_alpha": 0.45,
        "shadow_distance": 6.0, "shadow_angle": 45.0,
        "check_flag": 81, "name": "deco_line", "combo_info": {},
        "custom_points_in": [0.0] * 8, "custom_points_out": [0.0] * 8,
        "fill_render_style": {
            "color": {
                "solid": {"color": color},
                "gradient": {"color": [color] * 3, "alpha": [1.0] * 3,
                             "percent": [0.0, 0.5, 1.0], "angle": 0.0},
                "texture": {"path": "", "angle": 0.0, "range": 0,
                            "resource_id": ""},
            },
            "alpha": alpha,
        },
    }


def text_metrics(text, size, scale):
    """返回 (行数, 每行像素高, 字符像素宽)"""
    lines = text.split("\n")
    line_px = FONT_PX_PER_SIZE * size * LINE_FACTOR * scale
    char_px = FONT_PX_PER_SIZE * size * scale
    return lines, line_px, char_px


def highlight_shapes(text, size, scale, y_ratio, specs):
    """把 (行号, 起字符, 止字符) 换算成高亮矩形的位置与尺寸（x/y 为剪映单位）"""
    lines, line_px, char_px = text_metrics(text, size, scale)
    n = len(lines)
    out = []
    for (li, c0, c1) in specs:
        if li >= n:
            continue
        line = lines[li]
        center_line = (n - 1) / 2.0
        dy_px = (li - center_line) * line_px
        y = y_ratio - dy_px / (H / 2.0)                 # y 轴向上为正
        span_center = (c0 + c1) / 2.0
        dx_px = (span_center - len(line) / 2.0) * char_px
        x = dx_px / (W / 2.0)                            # x 单位为半个画布宽
        out.append((x, y, (c1 - c0) * char_px, char_px * BOX_H_FACTOR))
    return out


# ---------- 主流程 ----------
def main():
    # 指纹断言：脚本与所在项目必须一致，防止跨期同步覆盖带内容的脚本
    if PROJECT:
        assert PROJECT == os.path.basename(ROOT), (
            "脚本与项目不符：本文件属于「%s」，当前目录是「%s」。"
            "带内容的脚本禁止跨期同步——请用 tools/sync_tools.py 只同步纯工具。"
            % (PROJECT, os.path.basename(ROOT)))
    name = sys.argv[1] if len(sys.argv) > 1 else "浣溪沙·花中杰士（版式v2）"
    subs_path = sys.argv[2] if len(sys.argv) > 2 else SUBTITLE_JSON
    print(f"字幕表: {subs_path}")
    _tbl = json.load(open(subs_path, encoding="utf-8"))
    subs = _tbl["lines"]
    sub_end = subs[-1]["start"] + subs[-1]["duration"]

    def at(keyword, off=0.0):
        """锚点：找到含该关键词的第一条字幕，返回其起始时间"""
        for r in subs:
            if keyword in r["text"]:
                return r["start"] + off
        MISSING_ANCHORS.append(keyword)
        print(f"  ⚠ 未找到锚点「{keyword}」，跳过该卡片/标题")
        return None

    def at_after(keyword, off=0.0, t_min=0.0):
        """时间窗内锚点：只在 t_min 之后找。
        教训：同一句会在"通读"和"逐句讲解"里各出现一次，若只取首次出现，
        逐句高亮会被解析到组外，段长只剩 1 秒、range 重复。"""
        for r in subs:
            if r["start"] >= t_min - 0.01 and keyword in r["text"]:
                return r["start"] + off
        return at(keyword, off)

    folder = DraftFolder(DRAFTS_ROOT)
    script = folder.create_draft(name, W, H, FPS)
    draft_path = os.path.join(DRAFTS_ROOT, name)
    print(f"草稿目录: {draft_path}")

    # 背景
    if os.path.exists(BG_FILE):
        ref = script.append_track(TrackSpec(TrackType.video, "背景"))
        mat = PhotoMaterial(BG_FILE, W, H)
        script.add_segment(VideoSegment(mat, Timerange(0, int(sub_end * US))), ref)
        print(f"背景 {os.path.basename(BG_FILE)} 铺满 {sub_end:.1f}s")

    # 字幕
    ref = script.append_track(TrackSpec(TrackType.text, "口播字幕"))
    # 首尾相接的字幕会因 int() 截断而重叠 1 微秒，库会直接抛 SegmentOverlap。
    # 统一用 round 取整，并强制在相邻两条之间留 1ms 缝。
    subs_sorted = sorted(subs, key=lambda x: x["start"])
    n_clamped = 0
    for _i, r in enumerate(subs_sorted):
        _st = int(round(r["start"] * US))
        _du = int(round(r["duration"] * US))
        if _i + 1 < len(subs_sorted):
            _nxt = int(round(subs_sorted[_i + 1]["start"] * US))
            if _st + _du > _nxt - 1000:
                _du = _nxt - _st - 1000
                n_clamped += 1
        if _du <= 0:
            continue
        seg = TextSegment(r["text"], Timerange(_st, _du),
                          style=TextStyle(size=5.0, color=WHITE, align=1,
                                          bold=True,
                                          line_spacing=0),
                          clip_settings=ClipSettings(transform_y=Y_SUB),
                          background=TEXT_BOX)
        script.add_segment(seg, ref)
    print(f"口播字幕 {len(subs)} 条")

    # 卡片：按 y 分层归轨（同层不重叠）
    items = []          # (start, end, layer, build_fn)
    hi_shapes = []
    deco_shapes.clear()      # 高亮矩形：与词谱卡同层渲染
    # 板块标题时间先算出来：卡片不得在标题显示期间出现（否则正中标题压住卡片）
    section_times = []
    _slots = _tbl.get("title_slots") or []
    if len(_slots) >= len(SECTIONS):
        # 新规则（作者）：标题期间不出人声。
        # 空隙区间由 assemble_narration.py 落盘（title_slots），此处**直接读**，
        # 不再从"板块首句字幕时间"反推——反推会落进上一段音频里（教训）。
        for (_a, _b), (_text, _anchor) in zip(_slots, SECTIONS):
            section_times.append((float(_a), _text))
        print(f"板块标题：读 title_slots {len(_slots)} 个（落盘空隙），"
              f"每个 {TITLE_DUR:.2f}s")
    else:
        # 回退：没有 title_slots 时按锚点反推（旧行为，仅供调试）
        for _text, _anchor in SECTIONS:
            _st = at(_anchor)
            if _st is not None:
                section_times.append((_st, _text))
        section_times.sort()
        _TW = TITLE_DUR + 0.25
        section_times = [(max(0.0, _t - _TW), _n) for _t, _n in section_times]
        print(f"⚠ 未找到 title_slots，回退按锚点反推 {len(section_times)} 个标题"
              f"（标题可能压住人声！）")
    section_times.sort()
    title_windows = [(_t, _t + TITLE_DUR) for _t, _ in section_times]

# ============ 卡片引擎 v2（规范：卡片与视觉规范-v2.md）============
# 与 v1 的根本差异：卡片**成群**（同进同出共生死）、位置**分槽**、**允许重叠**、
# 活到**本阶段末尾**、阶段间 1~2 秒交接。v1 的"逐张锚定＋互相裁剪"作废。

    def _hl_ranges(text):
        """把 \ue000…\ue001 标记解析成逐字 range，并返回去掉标记的文本。"""
        plain, ranges, i = "", [], 0
        while i < len(text):
            if text[i] == HL_OPEN:
                j = text.find(HL_CLOSE, i)
                if j < 0:
                    plain += text[i + 1:]
                    break
                s0 = len(plain)
                plain += text[i + 1:j]
                ranges.append({"r": [s0, len(plain)], "color": HL_COLOR_LINE,
                               "bold": HL_BOLD,
                               "size_scale": HL_SIZE_LINE})
                i = j + 1
            else:
                plain += text[i]
                i += 1
        return plain, ranges

    # ── 第2条 bug 修复：入场动画重播 ──
    # v2 把一张卡切成多段（聚焦3段／呼吸3段／逐句N段），每段都加一次入场动画，
    # 于是观感是"入场动画播了好几遍"。这里给每个片段自动打上"属于哪张卡"的标记，
    # 发放动画时按卡分组：只有第一段给入场、最后一段给出场。
    class _Items(list):
        ck = 0

        def append(self, v):
            v[3]["card"] = self.ck
            super().append(v)

    items = _Items()           # (start, end, y, spec)
    n_group = 0
    group_log = []

    for g in CARD_GROUPS:
        st = at(g["enter"][0], g["enter"][1])
        if st is None:
            continue
        if g.get("exit"):
            en = at_after(g["exit"][0], g["exit"][1], st + 0.5)
        else:
            en = st + float(g.get("dur", 8.0))
        if en is None or en <= st + 0.5:
            en = st + float(g.get("dur", 8.0))
        en = min(en, sub_end)
        # 阶段间留 1~2 秒交接（规范 0.5）：本组比下一组的起点早收一点
        en = max(st + 1.0, en - float(g.get("handoff", 0.0)))
        # 板块标题避让（教训：v1 有、v2 重写时漏了 → 验收 19 处侵入）。
        # 在**阶段层面**处理：整组一起裁短或后移，组内卡片的"同生共死"不被破坏。
        if title_windows:
            for _ws, _we in title_windows:
                if min(en, _we) - max(st, _ws) <= 0.05:
                    continue
                if st < _ws - 0.2 and (_ws - 0.2) - st >= 2.0:
                    en = _ws - 0.2
                else:
                    _sh = _we - st
                    st += _sh
                    en += _sh
            if en - st < 1.0:
                continue

        made = 0
        # ── 第3条 bug 修复：单卡统一高度 ──
        # 作者：「当只有一个卡片时，你就让他们高度一样」。
        # 剪映的文字黑框按内容行数自动收缩，同是 3 行的卡也会因内容不同而高度不同。
        # 修法：整组只有一张卡时，用**上下对称的空行**补到固定行数——
        # 框变高、文字仍居中（空行上下各半）。≥4 行的卡（整首词卡/词谱卡）不补。
        _single = len(g["cards"]) == 1
        # 每张卡"自己的起点"（教训：整组共用 st + off=12.2 → 别名卡晚 12 秒）。
        # 范例规则：各卡按自己的锚点开播，**只共用结束时间**。
        _own = {}
        _nofocus = []
        for _c in g["cards"]:
            _k = _c.get("slot")
            # 每张卡自己的起播锚点：优先 card 自带的 enter，其次 focus 的第一段
            _f = (_c.get("enter") or (_c.get("focus") or [None])[0])
            _t = at_after(_f, 0.0, st) if _f else None
            if _t is None:
                if _k in _own:
                    # 同槽位的伙伴卡（名称+出处）跟它对齐 —— 合法，不算异常
                    _t = _own[_k]
                else:
                    # 教训：以前这里静默回退到组起点 st，导致"文案说了好久卡片才播"
                    # （别名四张卡齐刷刷堆在 129.7s）。现在**显式记录并告警**。
                    _nofocus.append((_k, str(_c.get("text", ""))[:12]))
                    _t = st
            _own[_k] = min(max(_t, st), max(st, en - 0.4))
        for _c in g["cards"]:
            _c["_st"] = _own.get(_c.get("slot"), st)
        if _nofocus and any((_c.get("enter") or _c.get("focus"))
                            for _c in g["cards"]):
            # 只有"同组其他卡有自己的锚点"时才值得告警——
            # 否则整组本来就该同起同止（如词谱+例词配对卡），不是异常。
            print(f"  ⚠ 组「{g.get('id')}」{len(_nofocus)} 张卡缺自己的锚点，"
                  f"已回退组起点：{[t for _, t in _nofocus]}")
        for c in g["cards"]:
            _Items.ck += 1                      # 每张卡一个新号（第2条）
            if _single and not c.get("seq"):
                _t = c.get("text", "")
                _n = len(_t.split("\n"))
                if _n < SINGLE_CARD_LINES:
                    _pad = SINGLE_CARD_LINES - _n
                    _top = _pad // 2
                    c = dict(c)
                    c["text"] = "\n" * _top + _t + "\n" * (_pad - _top)
            y = SLOT_Y[c["slot"]] + c.get("dy", 0.0)
            x = COL[c.get("col", "c")]
            sty = dict(CARD_STYLES.get(c.get("style"), STYLE_DEFAULT))
            if c.get("sty_override"):
                sty.update(FOCUS_ALPHA[c["sty_override"]])

            # ③ 呼吸器：把一段"带高亮"的卡切成三段首尾相接——
            # [无高亮(渐显)] [高亮(渐显)] [无高亮(渐隐)]
            # 刻意用"相接"而非"两段重叠"，否则会触发同槽位冲突检查。
            def _breathe(t0, t1, mk_hl, mk_plain):
                t0, t1 = max(t0, st), min(t1, en)
                if t1 - t0 <= 0.02:
                    return 0
                if (t1 - t0) < _BREATHE_MIN:
                    items.append((t0, t1, round(y, 3), mk_hl()))
                    return 1
                items.append((t0, t0 + _BREATHE, round(y, 3), mk_plain()))
                items.append((t0 + _BREATHE, t1 - _BREATHE, round(y, 3),
                              mk_hl()))
                items.append((t1 - _BREATHE, t1, round(y, 3), mk_plain()))
                return 3

            if c.get("seq"):
                # 逐句高亮：同一张卡切成 N 段，每段只把"当前那句"用隐形标记包起来。
                # 文本因标记位置不同而天然唯一，后处理可据此按段上色。
                def _mkseq(line):
                    raw = c["text"] if line is None else hl(c["text"], line)
                    return dict(text=raw, y=y, x=x, scale=c.get("scale", 1.0),
                                size=c.get("size", 5.0), anim=True, sty=sty,
                                ranges=None, col=c.get("col", "c"))

                def _emit(t0, t1, line):
                    if t1 - t0 < 0.3:
                        return 0
                    if line is None:
                        items.append((max(t0, st), min(t1, en), round(y, 3),
                                      _mkseq(None)))
                        return 1
                    return _breathe(t0, t1, lambda: _mkseq(line),
                                    lambda: _mkseq(None))

                marks = []
                _tmin = st
                for (anc, off, line) in c["seq"]:
                    t0 = at_after(anc, off, _tmin)
                    if t0 is not None:
                        marks.append((t0, line))
                        _tmin = t0 + 0.05
                if not marks:
                    continue
                marks.sort()
                for k, (t0, line) in enumerate(marks):
                    t1 = marks[k + 1][0] if k + 1 < len(marks) else en
                    made += _emit(t0, t1, line)
                # 第一句被念之前：整卡先亮着（不高亮任何句），保证本模块无空档
                if marks and marks[0][0] - st > 0.4:
                    made += _emit(c.get("_st", st), marks[0][0], None)
            elif c.get("focus"):
                # 聚焦放大（规范 2.1）：该卡在自己的讲解窗口内放大、黑框加深，
                # 其余时间缩小、黑框变淡。**拆段而不拆组**，避免子阶段互相抢时段。
                _a = at_after(c["focus"][0], 0.0, st)
                _b = (at_after(c["focus"][1], 0.0, (_a or st) + 0.1)
                      if len(c["focus"]) > 1 and c["focus"][1] else en)
                _a = _a if _a is not None else st
                _b = _b if _b is not None else en
                # 必须夹进"组被标题避让裁剪后的窗口"[st, en]。
                # 教训：at_after() 是全局搜字幕表，算出的 _a/_b 会超出 en，
                # 于是聚焦段绕过组级避让、侵入了板块标题时段（验收 2 处 FAIL）。
                _a = min(max(_a, c.get("_st", st)), en)
                _b = min(max(_b, _a), en)
                txt2, rgs2 = _hl_ranges(c["text"])
                for _t0, _t1, _sc, _ov in ((_a, _b, c.get("focus_scale", FOCUS_SCALE),
                                            "cur"),
                                           (_b, en, 1.0, "oth")):
                    if _t1 - _t0 < 0.3:
                        continue
                    _sty2 = dict(sty)
                    _sty2.update(FOCUS_ALPHA[_ov])
                    spec = dict(text=txt2, y=y, x=x, scale=_sc,
                                size=c.get("size", 5.0), anim=True,
                                sty=_sty2, ranges=rgs2 or None, pu=c.get("pu"),
                                col=c.get("col", "c"))
                    items.append((_t0, min(_t1, en), round(y, 3), spec))
                    made += 1
            else:
                txt, rgs = _hl_ranges(c["text"])
                if c.get("ranges"):
                    rgs = list(rgs) + list(c["ranges"])
                def _mkelse(hl_on):
                    return dict(text=txt, y=y, x=x, scale=c.get("scale", 1.0),
                                size=c.get("size", 5.0), anim=True, sty=sty,
                                ranges=(rgs or None) if hl_on else None,
                                pu=c.get("pu") if hl_on else None,
                                yun_lines=c.get("yun_lines") if hl_on else None,
                                col=c.get("col", "c"))

                # 有高亮（逐字 range 或词谱韵脚分色）才做呼吸感
                if rgs or c.get("pu"):
                    made += _breathe(st, en, lambda: _mkelse(True),
                                     lambda: _mkelse(False))
                else:
                    items.append((st, en, round(y, 3), _mkelse(True)))
                    made += 1
        n_group += 1
        group_log.append((g["id"], st, en, made))

    print(f"  卡片阶段 {n_group} 个 / 卡片片段 {len(items)} 个")
    for _gid, _a, _b, _n in group_log:
        if _n:
            print(f"    {_gid:<22} {_a:7.1f} → {_b:7.1f}s  ({_b - _a:5.1f}s)  {_n} 片")

    # ---- 几何消解：整首词卡不与上/下卡同框（第1条 bug，父代理实测）----
    # 整词卡 10 行、高约 468px（slot full=+0.144），而 upper(+0.576) 与
    # lower(-0.173)/lower2(-0.183) 的卡各约 180px，纵向必然相交（实测 6 对）。
    # 修法：把整词卡的**结束时间**收到"上/下卡最早开始"之前；若被压到 <1.2s
    # 则改为把上/下卡的开始推后（保底不产生碎段）。
    _FULL_Y, _NEI_Y = 0.144, (0.576, -0.173, -0.183)

    def _box_h(_sp):
        _n = len(_sp.get("text", "").split("\n"))
        return _n * _sp.get("size", 5.0) * 5.5 * 1.5 * _sp.get("scale", 1.0) + 56

    _res = []
    for _t0, _t1, _yy, _sp in items:
        if abs(_yy - _FULL_Y) < 0.01 and _box_h(_sp) > 300:
            _cut = None
            for _b0, _b1, _yb, _spb in items:
                if _yb is _yy and _b0 is _t0:
                    continue
                if any(abs(_yb - _n) < 0.01 for _n in _NEI_Y):
                    if min(_t1, _b1) - max(_t0, _b0) > 0.05:
                        _cut = _b0 if _cut is None else min(_cut, _b0)
            if _cut is not None:
                _t1 = min(_t1, _cut - 0.05)
                if _t1 - _t0 < 1.2:
                    _t1 = _t0 + 1.2
        _res.append((_t0, _t1, _yy, _sp))
    items = _res

    # ---- 同槽位冲突检查（规范 0.3：不同槽位允许重叠；同一槽位同时占用才算错）----
    slots = {}
    for st, en, y, spec in items:
        slots.setdefault((y, round(spec.get("x", 0.0), 3)), []).append(
            (st, en, spec))
    conflicts = []
    for _key, arr in slots.items():
        arr.sort(key=lambda v: (v[0], v[1]))
        for i in range(len(arr) - 1):
            a, b = arr[i], arr[i + 1]
            if min(a[1], b[1]) - max(a[0], b[0]) > 0.05:
                conflicts.append((_key, a, b))
    if conflicts:
        print()
        print("=" * 64)
        print(f"✗ 同槽位冲突：{len(conflicts)} 处（同一槽位被两张卡同时占用）")
        for (_yy, _xx), a, b in conflicts[:8]:
            print(f"   槽(y={_yy:+.3f}, x={_xx:+.3f})"
                  f"  「{a[2]['text'][:16]}」{a[0]:.1f}-{a[1]:.1f}s"
                  f"  ×  「{b[2]['text'][:16]}」{b[0]:.1f}-{b[1]:.1f}s")
        print("   修法：把其中一张换到别的槽位（SLOT_Y），或调整阶段进出时刻")
        print("=" * 64)
        sys.exit(1)
    print("同槽位检查：无冲突 ✓")

    # 分层打包：同一槽位的卡片共享一条轨（槽位内不重叠，已在上一步保证）
    layers = {}
    for st, en, ykey, spec in sorted(items, key=lambda v: (v[2], v[0])):
        _sk = (ykey, round(spec.get("x", 0.0), 3))
        layers.setdefault(_sk, []).append([st, en, spec])

    n_card = 0
    for li, ykey in enumerate(sorted(layers, reverse=True)):
        seq = sorted(layers[ykey], key=lambda v: v[0])
        fixed = []
        for st, en, spec in seq:
            # 阈值必须明显小于 _BREATHE(0.30)，否则 0.30s 的呼吸段会因
            # 浮点误差（0.2999999… < 0.3）被整段丢弃，只剩中段、留下空隙。
            if en - st < 0.24:
                continue
            fixed.append((st, en, spec))
        ref = script.append_track(TrackSpec(TrackType.text, f"卡片{li + 1}"))
        # 按"卡"分组，供动画发放判定首尾段（第2条）
        _card_groups = {}
        for _i0, (_s0, _e0, _sp0) in enumerate(fixed):
            _card_groups.setdefault(_sp0.get("card"), []).append(_i0)
        for _i, (st, en, spec) in enumerate(fixed):
            _sty = spec.get("sty") or STYLE_DEFAULT
            _box = TextBackground(color="#000000", alpha=_sty["alpha"],
                                  round_radius=_sty["radius"])
            seg = TextSegment(spec["text"], Timerange(int(st * US),
                                                      int((en - st) * US)),
                              style=TextStyle(size=spec.get("size", 5.0),
                                              color=hex_to_rgb(_sty["color"]),
                                              align=1, bold=True,
                                              vertical=_sty["vs"],
                                              letter_spacing=_sty["ls"],
                                              line_spacing=_sty["ms"]),
                              clip_settings=ClipSettings(
                                  transform_x=spec.get("x", 0.0),
                                  transform_y=spec["y"],
                                  scale_x=spec["scale"],
                                  scale_y=spec["scale"]),
                              background=_box)
            # ── 第2条 bug 修复：一张卡只发一次入场、一次出场 ──
            # 只有该卡的**第一段**给入场动画、**最后一段**给出场动画，中间段不给。
            # 注意：呼吸感/逐句高亮切换那类"软过渡"是设计，**不动**。
            if spec["anim"]:
                _grp = _card_groups.get(spec.get("card"))
                if _grp and _i == _grp[0]:
                    seg.add_animation(_anim(TextIntro, _sty["intro"])
                                      or TextIntro.渐显)
                if _grp and _i == _grp[-1]:
                    seg.add_animation(_anim(TextOutro, _sty["outro"])
                                      or TextOutro.渐隐)
            script.add_segment(seg, ref)
            CARD_STYLE_OF[spec["text"]] = spec
            n_card += 1
        print(f"  轨「卡片{li + 1}」槽(y≈{ykey[0]:+.3f}, x={ykey[1]:+.3f}) "
              f"放 {len(fixed)} 片")
    print(f"卡片片段共 {n_card} 片")

    # ---- 板块标题轨（字号15 正中 白色 启功行楷 2.73s，无背景框无动画）----
    title_ref = script.append_track(TrackSpec(TrackType.text, "板块标题"))
    plan = list(section_times)
    # 防重叠：前一个标题结束太晚就裁短
    fixed = []
    for i, (st, text) in enumerate(plan):
        dur = TITLE_DUR
        if i + 1 < len(plan):
            dur = min(dur, max(0.5, plan[i + 1][0] - st - 0.1))
        fixed.append((st, dur, text))
    n_title = 0
    for st, dur, text in fixed:
        seg = TextSegment(text, Timerange(int(st * US), int(dur * US)),
                          style=TextStyle(size=SIZE_TITLE, color=WHITE, align=1,
                                          bold=True, line_spacing=0),
                          clip_settings=ClipSettings(transform_y=Y_TITLE))
        _ti = _anim(TextIntro, TITLE_INTRO)
        _to = _anim(TextOutro, TITLE_OUTRO)
        if _ti:
            seg.add_animation(_ti)
        if _to:
            seg.add_animation(_to)
        script.add_segment(seg, title_ref)
        # 上下各一条装饰细横线，随标题同起同落
        # 第4条 bug：作者要求**去掉模块标题的上下双横线**。
        # 原来这里往 deco_shapes 塞两条 sticker 装饰线，现已停发；
        # deco_shapes 保持为空，下游 `if deco_shapes:` 自动跳过、不留空轨。
        pass
        n_title += 1
        print(f"  标题「{text}」@ {st:.1f}s (+{dur:.2f}s)")
    print(f"板块标题 {n_title} 个")

    script.duration = int(sub_end * US)
    script.save()

    # ---------- 后处理 ----------
    p = os.path.join(draft_path, "draft_content.json")
    c = json.load(open(p, encoding="utf-8"))

    # 字体
    texts = {t["id"]: t for t in c["materials"].get("texts", [])}
    n_sub = n_card_f = n_title_f = 0
    for tr in c["tracks"]:
        if tr.get("type") != "text":
            continue
        is_sub = tr.get("name") == "口播字幕"
        is_title = tr.get("name") == "板块标题"
        for seg in tr.get("segments", []):
            t = texts.get(seg.get("material_id"))
            if not t:
                continue
            t["line_spacing"] = 0.02
            t["bold_width"] = 0.008

            if is_title:
                # 板块标题：启功行楷（剪映预设，本机已缓存）+ 黑描边 + 阴影
                t["font_path"] = FONT_TITLE
                t["font_resource_id"] = TITLE_RESOURCE
                t["font_source_platform"] = 1
                t["fonts"] = [{
                    "id": str(uuid.uuid4()).upper(),
                    "resource_id": TITLE_RESOURCE,
                    "category_id": "preset", "category_name": "剪映预设",
                    "source_platform": 1, "path": FONT_TITLE,
                    "effect_id": TITLE_RESOURCE, "title": "启功行楷",
                    "request_id": "",
                }]
                t["text_color"] = "#ffffff"
                t["border_color"] = "#000000"
                t["border_width"] = TITLE_STROKE_W
                t["shadow_alpha"] = 0.9
                t["shadow_distance"] = 5.0
                t["shadow_angle"] = -45.0
                t["shadow_smoothing"] = 0.45
                t["shadow_point"] = {"x": 0.6363961030678928,
                                     "y": -0.6363961030678928}
                t["check_flag"] = 15
                t["background_style"] = 0
                try:
                    content = json.loads(t["content"])
                    txt = content.get("text", "")
                    for st in content.get("styles", []):
                        st["font"] = {"path": FONT_TITLE, "id": TITLE_RESOURCE}
                        st["size"] = SIZE_TITLE
                        st["useLetterColor"] = True
                        st["range"] = [0, len(txt)]
                        st["strokes"] = [{
                            "content": {"render_type": "solid",
                                        "solid": {"color": [0, 0, 0]}},
                            "width": TITLE_STROKE_W, "mode": 0}]
                    t["content"] = json.dumps(content, ensure_ascii=False,
                                              separators=(",", ":"))
                except Exception as e:
                    print(f"  标题样式写入失败: {e}")
                n_title_f += 1
                continue

            if is_sub:
                t["font_path"] = SY_CACHE
                t["font_resource_id"] = SY_RESOURCE
                t["font_source_platform"] = 1
                t["fonts"] = [{
                    "id": str(uuid.uuid4()).upper(), "resource_id": SY_RESOURCE,
                    "category_id": "preset", "category_name": "剪映预设",
                    "source_platform": 1, "path": SY_CACHE,
                    "effect_id": SY_RESOURCE, "title": SY_TITLE,
                    "request_id": ""}]
                sfont = {"path": SY_CACHE, "id": SY_RESOURCE}
                n_sub += 1
            else:
                t["font_path"] = FONT_CARD
                sfont = {"path": FONT_CARD, "id": ""}
                n_card_f += 1
            try:
                content = json.loads(t["content"])
                for st in content.get("styles", []):
                    st["font"] = sfont
                t["content"] = json.dumps(content, ensure_ascii=False,
                                          separators=(",", ":"))
            except Exception as e:
                print(f"  字体写入失败: {e}")
    print(f"字体：字幕 {n_sub} -> 思源中宋；卡片 {n_card_f} -> 华文楷体；"
          f"板块标题 {n_title_f} -> 启功行楷（含描边阴影）")

    # 标题装饰线（同样必须是 sticker 轨，剪映才渲染）
    if deco_shapes:
        shapes = c["materials"].setdefault("shapes", [])
        track = {"id": str(uuid.uuid4()).upper(), "type": "sticker",
                 "is_default_name": False, "name": "标题装饰",
                 "segments": []}
        for (st, en, dx, dy, w, h, col, al) in deco_shapes:
            sm = make_deco(w, h, col, al)
            shapes.append(sm)
            track["segments"].append({
                "id": str(uuid.uuid4()).upper(),
                "target_timerange": {"start": int(st * US),
                                     "duration": int((en - st) * US)},
                "render_timerange": {},
                "clip": {"scale": {"x": 1.0, "y": 1.0},
                         "transform": {"x": dx, "y": dy}, "flip": {}},
                "uniform_scale": {},
                "material_id": sm["id"],
                "extra_material_refs": [],
                "render_index": 14000,
                "enable_lut": False, "enable_adjust": False,
                "enable_hsl": False, "track_render_index": 0,
                "responsive_layout": {}, "enable_adjust_mask": False,
                "source": "segmentsourcenormal",
            })
        c["tracks"].append(track)
        _idx = len(c["tracks"]) - 1
        for _sg in track["segments"]:
            _sg["track_render_index"] = _idx
        print(f"标题装饰线 {len(deco_shapes)} 条 -> sticker 轨")

    # 卡片逐字着色 / 多字号（按 range 写多个 styles）
    _n_rng = 0
    for tr in c["tracks"]:
        if not (tr.get("name") or "").startswith("卡片"):
            continue
        for seg in tr.get("segments", []):
            t = texts.get(seg.get("material_id"))
            if not t:
                continue
            try:
                content = json.loads(t["content"])
            except Exception:
                continue
            txt = content.get("text", "")
            base_styles = content.get("styles") or []
            if not base_styles:
                continue
            spec = CARD_STYLE_OF.get(txt)
            if not spec:
                continue
            ranges = []

            # 解析隐形高亮标记（逐句高亮：讲到哪句，哪句变亮变大）
            if HL_OPEN in txt or HL_OPEN_S in txt:
                _buf, _i2 = "", 0
                while _i2 < len(txt):
                    _ch = txt[_i2]
                    if _ch in (HL_OPEN, HL_OPEN_S):
                        _is_struct = (_ch == HL_OPEN_S)
                        _close = HL_CLOSE_S if _is_struct else HL_CLOSE
                        _j2 = txt.find(_close, _i2)
                        if _j2 < 0:
                            break
                        _s0 = len(_buf)
                        _buf += txt[_i2 + 1:_j2]
                        _bs = float(base_styles[0].get("size") or 5.0)
                        if _is_struct:
                            # 特殊结构：只换色，不放大（与逐句高亮区分开）
                            ranges.append({"r": [_s0, len(_buf)],
                                           "color": HL_COLOR_STRUCT})
                        else:
                            ranges.append({"r": [_s0, len(_buf)],
                                           "color": HL_COLOR_LINE,
                                           "size": round(_bs * HL_SIZE_LINE, 2)})
                        _i2 = _j2 + 1
                    else:
                        _buf += txt[_i2]
                        _i2 += 1
                txt = _buf
                content["text"] = txt
                t["content"] = json.dumps(content, ensure_ascii=False,
                                          separators=(",", ":"))

            if spec.get("pu"):
                # 词谱卡：按字分类着色（中灰 / 平暖 / 仄冷 / 韵句金）
                # 但**已被结构/逐句高亮覆盖的字要跳过**，否则逐字色会盖掉结构色
                _hlspan = [(int(r["r"][0]), int(r["r"][1])) for r in ranges]

                def _in_hl(_i):
                    return any(_a <= _i < _b for _a, _b in _hlspan)

                cur_cat, cur_start = None, 0
                for i, ch in enumerate(txt + "\x00"):
                    cat = None if _in_hl(i) else PU_COLORS.get(ch)
                    if cat != cur_cat:
                        if cur_cat is not None and i > cur_start:
                            ranges.append({"r": [cur_start, i], "color": cur_cat})
                        cur_cat, cur_start = cat, i
            elif spec.get("ranges"):
                ranges = list(spec["ranges"])

            if not ranges:
                continue
            # 剪映要求 styles 的 range **无缝铺满全文**（范例：range=[0,9]+[9,132]）。
            # 只写"高亮段"会留下未覆盖区 → 整段糊成高亮色。
            # 这里把未高亮的部分用不带颜色覆盖的基础段补齐。
            ranges = sorted(ranges, key=lambda _r: int(_r["r"][0]))
            _tiled, _cur = [], 0
            for _rg in ranges:
                _s0, _e0 = int(_rg["r"][0]), int(_rg["r"][1])
                if _s0 > _cur:
                    _tiled.append({"r": [_cur, _s0]})
                _tiled.append(_rg)
                _cur = max(_cur, _e0)
            if _cur < len(txt):
                _tiled.append({"r": [_cur, len(txt)]})
            ranges = _tiled

            base = dict(base_styles[0])
            new_styles = []
            for rg in ranges:
                st2 = json.loads(json.dumps(base))
                st2["range"] = [int(rg["r"][0]), int(rg["r"][1])]
                st2["useLetterColor"] = True
                if rg.get("size"):
                    st2["size"] = float(rg["size"])
                if rg.get("color"):
                    rgb = hex_to_rgb(rg["color"])
                    st2.setdefault("fill", {})
                    st2["fill"] = {"content": {
                        "render_type": "solid",
                        "solid": {"color": [rgb[0], rgb[1], rgb[2]]}}}
                new_styles.append(st2)
            content["styles"] = new_styles
            t["content"] = json.dumps(content, ensure_ascii=False,
                                      separators=(",", ":"))
            _n_rng += 1
    if _n_rng:
        print(f"逐字着色/多字号：{_n_rng} 个卡片素材")

    # 高亮矩形（形状素材 + sticker 轨 —— 轨类型必须是 sticker，剪映才渲染）
    if hi_shapes:
        shapes = c["materials"].setdefault("shapes", [])
        track = {"id": str(uuid.uuid4()).upper(), "type": "sticker",
                 "is_default_name": True, "segments": []}
        for (st, en, hx, hy, wpx, hpx) in hi_shapes:
            sm = make_shape(wpx, hpx)
            shapes.append(sm)
            track["segments"].append({
                "id": str(uuid.uuid4()).upper(),
                "target_timerange": {"start": int(st * US),
                                     "duration": int((en - st) * US)},
                "render_timerange": {},
                "clip": {"scale": {"x": 1.0, "y": 1.0},
                         "transform": {"x": hx, "y": hy}, "flip": {}},
                "uniform_scale": {},
                "material_id": sm["id"],
                "extra_material_refs": [],
                "render_index": 15000,
                "enable_lut": False,
                "enable_adjust": False,
                "enable_hsl": False,
                "track_render_index": 0,
                "responsive_layout": {},
                "enable_adjust_mask": False,
                "source": "segmentsourcenormal",
            })
        c["tracks"].append(track)
        idx = len(c["tracks"]) - 1
        for seg in track["segments"]:
            seg["track_render_index"] = idx
        print(f"高亮矩形 {len(hi_shapes)} 个 -> sticker 轨（金色 #ffd000 α{HI_ALPHA}）")

    # 悬空引用清理
    known = set()
    for arr in c["materials"].values():
        if isinstance(arr, list):
            for m in arr:
                if isinstance(m, dict) and m.get("id"):
                    known.add(m["id"])
    stripped = 0
    for tr in c["tracks"]:
        for seg in tr.get("segments", []):
            refs = seg.get("extra_material_refs")
            if refs:
                keep = [r for r in refs if r in known]
                stripped += len(refs) - len(keep)
                seg["extra_material_refs"] = keep
    print(f"清理悬空引用 {stripped} 个")

    json.dump(c, open(p, "w", encoding="utf-8"), ensure_ascii=False,
              separators=(",", ":"))
    print(f"\n时长 {c['duration'] / US:.1f}s  轨道 {len(c['tracks'])} 条  "
          f"文件 {os.path.getsize(p)} 字节")

    # ---------- 硬关口：锚点复查 ----------
    # 卡片/板块标题都靠「锚点字符串」定位到台词。改文案后锚点可能失配，
    # 表现为卡片或标题**静默消失**——在剪辑软件里很难肉眼发现。
    if MISSING_ANCHORS:
        print()
        print("=" * 64)
        print(f"✗ 锚点复查失败：{len(MISSING_ANCHORS)} 个锚点在字幕表里找不到")
        for _a in dict.fromkeys(MISSING_ANCHORS):
            print(f"    「{_a}」")
        print("  这些卡片/板块标题已被跳过，成片会缺内容。")
        print("  修法：核对文案是否改过这句 → 改 build_cipai_v2.py 里的锚点字符串")
        print("=" * 64)
        sys.exit(1)
    print("锚点复查：全部命中 ✓（卡片与板块标题均未丢失）")


if __name__ == "__main__":
    main()
