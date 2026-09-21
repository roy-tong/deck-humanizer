# deck-humanizer

给 PPT / deck / 演示文案去 AI 味、去机翻味的 skill。按演示场景重写：**页标题写结论、要点可扫读、讲者备注能开口讲、BP 段落业务方直读。**

一句话立场：演示文案是拿来讲和扫的，不是拿来读的。听众只有两种状态——抬头扫一眼页面，或低头听你说话，所有规则都从这两个状态倒推。

## 为什么需要它

AI 生成的 deck 文案有一组稳定病灶，通用的「去 AI 味」工具管不到演示场景的专属问题：

| 病灶 | 长什么样 | 演示场景里为什么致命 |
| --- | --- | --- |
| 主题式标题 | 「市场分析」「产品概述」 | 十页扫完什么也没记住 |
| 二元对比骨架 | 「不是 X，而是 Y」 | 在 deck 里密度放大最快，页标题尤其不能靠它造定位感 |
| 金句收尾条 | 「让每一笔交易，都成为通往未来商业的注脚」 | 单看还行，十页连读像在朗诵 |
| 中英混杂直译 | 「通过 deep integration of...」 | 机翻味最重的一类 |
| 形容词要点 | 「强大的性能 · 极致的安全」 | 扫过去不知道要干什么 |
| 念稿备注 | 「本页将阐述……综上所述……」 | 讲者备注是说话，不是念稿 |
| 无源最高级 | 「行业第一」「海量用户」 | 在 BP 里等于撒谎 |

deck-humanizer 同时守住事实边界：术语、真实数据+来源、`【待填】` 待填位、表格对照列、行业通用缩写，任何改写力度下都不动。

## 四种子场景

| 子场景 | 核心规则 |
| --- | --- |
| 页标题 | 写结论不写主题；一句一断言；建议 ≤16 字；动词或判断词在场 |
| 页面正文要点 | 一页一观点；单组 ≤5 条、单条 ≤2 行；动词开头、数字收尾；删承接词 |
| 讲者备注 | 说话不是念稿；不复读页面；写「这页为什么存在 + 过渡 + 预埋问答」 |
| BP 段落文案 | 业务方直读测试（谁对谁做什么、怎么赚钱、凭什么成立）；杀二元对比 / 中英混杂 / 金句收尾 / 翻译腔 |

改写力度分三档：`minimal`（只杀致命词）→ `standard`（默认，含结构改写）→ `aggressive`（整页重写 + 拆并页建议）。输出固定两件：**修订稿**（与输入同形态）+ **逐条修改说明**（位置 / 原文 / 改后 / 问题族 / 理由）。

## 安装

适用于任何支持 skills 目录约定的 agent 环境（ZCode、Claude Code 等）：

```bash
git clone https://github.com/roy-tong/deck-humanizer.git
cp -r deck-humanizer ~/.agents/skills/
```

或放进项目的 `.agents/skills/` / `.claude/skills/` 目录随仓库走。skill 自包含，不依赖本仓库之外的任何文件。

## 用法

装好后对 agent 说：

```
帮我把这份 BP 的文案去 AI 味，重点改标题和每页要点
把这页 slide 文案改自然一点，太像 ChatGPT 写的了
演讲稿帮我去一下翻译腔
先别改，先标一下这份 deck 哪里像 AI
```

输入形态不限：Markdown 大纲、`deck.json`、Python 内容数据源（`DECK = [...]`）、从 PPT 扒出来的散文本。JSON 进 JSON 出，键结构不变。

### 静态检查脚本

零第三方依赖，`python3` 直接跑，只定位、从不改写：

```bash
python3 scripts/check_deck_copy.py deck.json      # deck JSON（slides 数组）
python3 scripts/check_deck_copy.py content.py     # Python 内容数据源（DECK 列表）
python3 scripts/check_deck_copy.py slides.md      # Markdown / 纯文本大纲
```

输出 `WARN / HINT` 两级，带 slide 和字段路径；`【待填】` 不会报——它是事实边界不是病灶。实测在人工打磨过的真实 deck 上 0 WARN、个位数 HINT，在 AI 初稿上成片命中。

### 示例

**Before**（典型 AI 初稿）：

> 我们不是又一个比价工具，而是重新定义支付体验的智能入口。通过 deep integration of banking privileges 与 real-time settlement capabilities，我们致力于赋能用户做出更明智的消费决策。让每一笔交易，都成为通往未来商业的注脚。

**After**：

> 用户要的是一句能听懂的话：「这单怎么付最便宜」。我们把银行卡权益、银行券、积分、活动、商户优惠放在一起算，给出最省钱的付法，并直接完成支付。

90 个字改到 70 个字，信息量没减——原来那段里唯一的实质信息就是「合并算优惠 + 完成支付」。

## 目录结构

```
deck-humanizer/
├── SKILL.md                      # 行为合同：子场景规则 / 检查清单 / 力度分级 / 输出合同
├── references/
│   ├── phrases-deck.md           # deck 专属词表（Tier 分级 + 翻译腔 + 无源最高级）
│   ├── structures-deck.md        # 14 条 deck 结构反模式，各带检测与保留条件
│   └── examples.md               # 5 组 Before/After，覆盖四种子场景与保护边界
├── scripts/
│   └── check_deck_copy.py        # 静态检查（md / json / py 三种输入）
└── evals/                        # 带标注的 fixture：输入 → 期望输出要点
```

## 边界

- 不做长文、公众号、README、聊天回复的去 AI 味——行数上限和口语规则会把它们改坏，那些交给通用文风清理工具
- 不做排版、配色、图表选型，只管文字
- 不编数据：没有真实数据的板块保持 `【待填】`，改写永不新增事实、数字或责任主体

## License

[MIT](./LICENSE) © 2026 roy-tong
