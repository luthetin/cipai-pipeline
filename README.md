# 词牌产线 · cipai-pipeline

**把一个词牌名，变成一集可以直接剪的长片草稿。**

Given a 词牌 name (a Chinese ci tune pattern), this pipeline produces a full episode draft:
research pack → narration script → cloned-voice TTS → subtitle table → forced alignment →
card layout → music → a timeline written into a video editor → 17 automated acceptance gates.

> 这套东西是我自己做 B 站《词牌介绍》栏目时用的产线，18 个词牌已经跑过。
> 现在把**能公开的那部分**放出来：编排、规范、验收关口。剪映草稿写入依赖第三方库（见下），
> 解密相关的工具不在本仓库，也不建议你去找。

---

## 它解决什么问题

十分钟的科普片不难，难的是**三十分钟的长片不出错**：字幕和配音差半秒，观众立刻出戏；
卡片压到板块标题，节奏就散；一条字幕碎闪，整段的观感就塌。

所以这条产线的重心不在"生成文案"，在**能不能验收**：
`verify_draft.py` 用 17 条量化关口把成品草稿逐项对一遍，任何一项不过就不许交付。

```
素材文件全部存在           悬空引用为 0              轨道结构齐全
同槽位无时间冲突           卡片未侵入标题时段         卡片框几何不相交（数值化）
板块标题窗口内无字幕无配音   字体三处齐全              片头出现词牌名
配音覆盖到最后一句话        文案全部进入字幕          配音文本无 TTS 误读符号
版权卡列出全部实际曲目      长文本不重复展示          单卡停留时长上限
字幕可读性（碎闪/语速）      正体词谱内容（平仄谱 + 例词）
```

---

## 目录

| 路径 | 内容 |
| --- | --- |
| `docs/总纲.md` | 整条产线的总纲：角色、阶段、硬规则、禁做清单 |
| `docs/工序与规格详解.md` | 每一道工序的输入输出、参数、验收点 |
| `docs/关口清单.md` | 17 项关口 + 6 个独立关口，逐条写清判据与命令 |
| `docs/卡片与视觉规范-详解.md` | 卡片版式、字号、行宽、入场与留白（33KB，最长的一份） |
| `docs/教训总表.md` | 踩过的坑逐条留下：现象、原因、改法 |
| `docs/操作纪律.md` | 不许做的事（跨期复制、改草稿、覆盖素材……） |
| `docs/故障速查.md` | 症状 → 排查顺序 |
| `docs/核心章节原文.md` | 各关口依赖的原文与判据出处 |
| `scripts/` | 33 个脚本：建项目、写草稿、对齐、字幕、版式、验收 |
| `templates/` | 配乐池、背景提示词（不含音频与图片） |

---

## 快速开始

```bash
# 1. 依赖
pip install pyJianYingDraft        # 草稿写入（Apache-2.0），本仓库不附带
pip install funasr               # 强制对齐（可选，做字幕对齐才需要）

# 2. 环境变量（都可以不设，脚本里给了占位默认值，但改了才跑得动）
set CIPAI_WORKSPACE=C:\cipai\workspace   # 项目根：每期一个子目录
set JY_DRAFTS=C:\cipai\drafts            # 视频编辑器的草稿目录
set CIPAI_VENDOR=C:\cipai\vendor         # 放 pyjianyingdraft 的位置（可选）

# 3. 建一期
python scripts/new_project.py 贺新郎

# 4. 按 docs/工序与规格详解.md 一步步行进；最后
python scripts/verify_draft.py <草稿名> --subs 贺新郎-字幕表-对齐.json --script 贺新郎-口播文案-v1.md
```

---

## 脚本一览（按阶段）

| 阶段 | 脚本 |
| --- | --- |
| 脚手架 | `new_project.py` `sync_tools.py` |
| 文案 → 字幕 | `script_to_subtitles.py` `lint_tts_text.py` `measure_prosody.py` |
| 配音 → 对齐 | `gen_narration.py` `align_funasr.py` `align_subtitles.py` `align_subtitles_para.py` `assemble_narration.py` `timing_from_audio.py` |
| 版式 → 草稿 | `build_cipai_v2.py`（核心，1400 行）`mock_layout.py` `render_contact.py` `add_intro.py` `add_music.py` `finalize_bg.py` `inject_audio.py` |
| 验收 | `verify_draft.py` `check_anchor_timing.py` `check_content_block.py` `check_overlap.py` `check_paths.py` `check_vip_resources.py` `check_project_fingerprint.py` |
| 杂项 | `font_test.py` `ref_rhythm.py` `find_fluent_ref.py` `prep_backgrounds.py` `build_gallery.py` `cleanup_drafts.py` `migrate_narration.py` `comfy_gen.py` `gen_set.py` |

---

## 不包含什么（重要）

| 不包含 | 原因 |
| --- | --- |
| 视频编辑器草稿的**解密/加密**工具 | 那属于规避软件保护措施，本仓库不提供、也不建议使用。脚本只处理**明文**草稿 |
| 第三方包（pyJianYingDraft、funasr、cffi 等） | 用 pip 装，不 vendor |
| 18 期的语料、文献包、成片、音频 | 体积大，且含第三方文本与个人素材 |
| TTS 模型与音色样本 | 涉及声音权与模型许可，自行接入 |

草稿写入用的是 `pyJianYingDraft`（Apache-2.0；上游有多个维护分支，例如 [Guanyixuan](https://github.com/GuanYixuan/pyJianYingDraft) 与 [aoguai](https://github.com/aoguai/pyJianYingDraft) 的版本，本仓不附带、也不绑定具体分支），
本仓库只负责**内容、版式、时间轴与验收**，不重复实现那层。

---

## 这份代码的边界

- 是**个人自用产线抽出来的参考实现**，不是打磨过的产品：路径、字体、编辑器版本都与具体机器有关。
- 版式与词谱部分是按**中文长调**（两段以上、百字以上）设计的，短调要自己调。
- 文档是中文的，代码注释也是。要英文版接口说明可以照着 `docs/工序与规格详解.md` 翻。

### 路径对照（读文档时用）

文档是从我本机的工作目录直接抽出来的，里面还留着几个目录名。对上号就行：

| 文档里写的 | 在本仓库/本机对应 |
| --- | --- |
| `skills\cipai-video\` | 本仓库根目录 |
| `skills\cipai-video\scripts\` | 本仓库 `scripts/` |
| `DSH工作流入门\`（工作区根） | `%CIPAI_WORKSPACE%`（默认 `C:\cipai\workspace`） |
| `JianyingPro Drafts\`（草稿目录） | `%JY_DRAFTS%`（默认 `C:\cipai\drafts`） |

---

## License

- 代码：**MIT**
- 文档（`docs/`、`templates/` 下的 `.md`）：**CC BY 4.0**

用得上就拿去用。遇到坑也欢迎开 issue，我这边 18 期踩过的坑大多已经写进 `docs/教训总表.md`。
