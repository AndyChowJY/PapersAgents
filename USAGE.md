# PapersAgents 使用指南

> 通用科研文献抓取系统 — 任何研究领域适用

---

## 目录

1. [环境准备](#1-环境准备)
2. [项目结构速览](#2-项目结构速览)
3. [配置你的研究领域](#3-配置你的研究领域)
4. [常用命令](#4-常用命令)
5. [Sci-Hub 配置](#5-sci-hub-配置)
6. [高级用法](#6-高级用法)
7. [常见问题](#7-常见问题)

---

## 1. 环境准备

### 1.1 安装

```bash
# 要求 Python 3.10+
cd D:\ProjectRepository\PapersAgents
pip install -e .
```

### 1.2 配置 API Keys

```bash
# 复制环境变量模板
cp .env.example .env

# 编辑 .env，至少填入 CONTACT_EMAIL（用于 polite pool）
# 推荐申请以下免费 API Key（申请链接在 .env.example 中）：
#   - NCBI_API_KEY（PubMed 提速 3→10 req/s）
#   - S2_API_KEY（Semantic Scholar 提速 + Bulk Search）
#   - CORE_API_KEY（CORE 全文搜索）
```

### 1.3 验证安装

```bash
papers-agents search --query "machine learning" --max-results 10
```

如果看到各数据源返回的论文列表，说明安装成功。

---

## 2. 项目结构速览

```
PapersAgents/
├── config/
│   ├── settings.yaml          ← 主配置（数据源限流、输出路径）
│   ├── keywords.yaml          ← ★ 你的检索关键词（必须定制）
│   └── journal_whitelist.yaml ← ★ 你的领域期刊分级（可选）
├── src/                       ← 源代码（一般不需要修改）
├── .env                       ← ★ API Keys（从 .env.example 复制）
├── .env.example               ← 环境变量模板（参考用）
├── data/                      ← SQLite 数据库 + 缓存（自动生成）
├── outputs/                   ← PDF + 元数据 + 报告（自动生成）
├── logs/                      ← 运行日志（自动生成）
└── README.md                  ← 项目说明
```

★ 标记的 3 个文件是你需要定制的。

---

## 3. 配置你的研究领域

这是使用本工具最关键的一步。你需要配置两个文件：

### 3.1 配置检索关键词（必选）

编辑 `config/keywords.yaml`：

```yaml
# 把你的领域关键词替换下面的示例

core:
  - "your main research topic"
  - "alternative term for your topic"

subfield_1:           # ← 把这个 key 重命名为你的子方向名称
  - "specific subtopic A"
  - "specific subtopic B"

subfield_2:           # ← 把这个 key 重命名为你的子方向名称
  - "specific subtopic C"

methods:              # 方法关键词
  - "machine learning"
  - "DFT calculation"
```

**规则**：
- YAML key 名随意取，程序只读取 key 下的关键词列表
- 关键词支持布尔运算符（AND/OR/NOT），取决于各 API 的查询语法
- 不需要的 key 可以删除，程序会自动跳过空列表

### 3.2 配置期刊分级白名单（可选）

编辑 `config/journal_whitelist.yaml`：

```yaml
tier_1:               # 顶级期刊（评分 +40 分）
  - "Nature"
  - "Science"
  - "你的领域顶级期刊名"

tier_2:               # 优秀期刊（评分 +25 分）
  - "你的领域好期刊"

tier_3:               # 良好期刊（评分 +15 分）
  - "你的领域普通期刊"
```

**规则**：
- 期刊名不区分大小写，支持部分匹配（"Nature" 会匹配 "Nature Communications"）
- 不需要三个分级都用 — 删掉不需要的 tier 即可
- 不配置此文件也可以正常使用，只是质量评分功能不可用

### 3.3 配置评分权重（可选）

在 `config/settings.yaml` 的 `quality` 段调整：

```yaml
quality:
  citation_weight: 0.3    # 被引加权（0~1，越大被引越重要）
  recency_weight: 0.2     # 时效性权重（0~1，越大新论文越重要）
  oa_bonus: 10.0          # OA 论文加分（0~20）
  tier_1_ratio: 0.4       # 顶级期刊最低筛选比例
```

---

## 4. 常用命令

### 4.1 搜索论文元数据（不下载 PDF）

```bash
# 基础搜索
papers-agents search --query "single atom catalyst" --max-results 100

# 限定年份
papers-agents search --query "CO2 reduction" --year-from 2023 --year-to 2024

# 使用自定义配置
papers-agents search -c my_config.yaml --query "machine learning" -n 500
```

### 4.2 搜索并下载 PDF

```bash
# 基础下载（OA PDF + Sci-Hub 回退）
papers-agents download --keywords "photocatalysis,water splitting" --max-results 200

# 限定最近 3 年
papers-agents download --keywords "electrocatalysis" --year-from 2023 --max-results 100

# 串行模式（调试用）
papers-agents download --keywords "DFT" --no-parallel
```

### 4.3 查看状态

```bash
papers-agents status
```

---

## 5. Sci-Hub 配置

### 5.1 工作原理

PDF 下载器按以下优先级依次尝试，任一成功即停止：

```
1. arXiv 直链          → 最快，仅限预印本
2. OA PDF 直链          → API 返回的开放获取链接
3. Semantic Scholar    → S2 API 的 openAccessPdf 字段
4. Unpaywall           → OA 状态查询服务
5. PubMed Central      → 生命科学领域
6. CORE API            → OA 全文聚合
7. Sci-Hub             → 付费论文下载（主要覆盖 2023 年前）
8. DOI landing page    → 最后的尝试
```

### 5.2 镜像配置

当前已验证可用的镜像（`config/settings.yaml` → `scihub.mirrors`）：

```yaml
scihub:
  mirrors:
    - "https://sci-hub.mobi"
    - "https://www.sci-hub.shop"
    - "https://www.sci-hub.ee"
    - "https://www.sci-hub.vg"
    - "https://www.sci-hub.mk"
```

**镜像更新**：
- Sci-Hub 域名变动频繁，建议每 1-2 个月更新镜像列表
- 实时查询可用镜像：浏览器直接访问上述地址测试
- 也可以通过环境变量临时指定：`SCIHUB_MIRRORS=https://new-mirror.com,https://another.com`

### 5.3 控制 Sci-Hub 使用

```yaml
scihub:
  enabled: true              # 设为 false 禁用 Sci-Hub
  max_year: 2023             # 超过此年份的论文直接跳过 Sci-Hub（仍尝试其他源）
```

### 5.4 法律声明

Sci-Hub 在某些地区/机构可能涉及版权问题。本工具将其作为可选项提供，请自行了解并遵守所在机构的相关政策。

---

## 6. 高级用法

### 6.1 调整反爬参数

在 `config/settings.yaml` 的对应数据源段修改：

```yaml
sources:
  pubmed:
    rate_limit: 5.0          # 每秒请求数（PubMed 有 Key 时 10/s）
    min_interval: 0.2        # 最小请求间隔（秒）
    max_retries: 5           # 失败重试次数
```

### 6.2 代理配置

```bash
# 在 .env 中设置
HTTP_PROXY=http://127.0.0.1:7890
HTTPS_PROXY=http://127.0.0.1:7890

# 多代理轮换
PROXY_LIST=http://127.0.0.1:7890,http://127.0.0.1:7891
```

### 6.3 输出目录配置

所有输出在 `outputs/` 下：

```
outputs/
├── pdfs/          ← 下载的 PDF 文件
├── metadata/      ← JSON/CSV 论文元数据
└── reports/       ← Markdown 分析报告
```

可通过 `config/settings.yaml` → `output` 段修改路径。

### 6.4 从旧系统迁移历史记录

如果之前使用过 JSON 格式的下载历史：

```bash
python scripts/migrate_history.py /path/to/old_history.json --db-path data/history.db
```

### 6.5 被网站拦截时使用 Kimi WebBridge

如果某些学术网站在命令行无法访问（被拦截），可以通过浏览器代理：

```bash
# 安装（仅需一次）
irm https://cdn.kimi.com/webbridge/install.ps1 | iex

# 检查状态
& "$env:USERPROFILE\.kimi-webbridge\bin\kimi-webbridge.exe" status
```

安装后，工具可以通过你的浏览器访问被拦截的网站。

---

## 7. 常见问题

### Q: 抓取量太少怎么办？

1. **扩大关键词覆盖**：在 `keywords.yaml` 中增加更多相关关键词和同义词
2. **放宽年份限制**：去掉 `--year-from` 参数
3. **增加每个源的 max_results**：`--max-results 500`
4. **申请 S2_API_KEY**：有 Key 后可使用 Bulk Search，获取更多论文
5. **启用 Sci-Hub**：付费论文的主要获取渠道

### Q: Sci-Hub 总是下载失败？

1. 检查网络是否能访问 sci-hub.mobi（在浏览器直接打开测试）
2. 如被 ISP 屏蔽，尝试使用代理（设置 `HTTPS_PROXY` 环境变量）
3. 更新镜像列表（在浏览器搜索 "Sci-Hub mirror 2026" 获取最新域名）
4. 注意 Sci-Hub 主要覆盖 2023 年前的文献

### Q: 某个数据源总是返回 0 结果？

1. 检查 .env 中对应的 API Key 是否正确（S2/CORE 无 Key 或 Key 错误会限频）
2. 在 `settings.yaml` 中将该源的 `enabled` 设为 `false` 跳过
3. 查看 `logs/crawler.log` 中的详细错误信息

### Q: PDF 下载速度太慢？

1. 增大 `parallel_workers`（`settings.yaml` → `crawler.parallel_workers`）
2. 减小 `download_delay`（默认 3.0 秒，可降到 1.0）
3. 使用代理避免 ISP 限速

### Q: 如何换成完全不同的研究领域？

只需修改 2 个文件，其他什么都不需要动：

1. `config/keywords.yaml` → 换成新领域的关键词
2. `config/journal_whitelist.yaml` → 换成新领域的期刊（或留空）

### Q: 出现 "所有 API Key 未配置" 警告？

没有 API Key 也可以正常使用，只是速度和功能受限：
- PubMed：3 req/s（有 Key 时 10 req/s）
- S2：仅 Relevance Search（无 Key 不能用 Bulk Search）
- CORE：不可用（CORE 必须有 Key）
- 其他源：不受影响