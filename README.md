# PapersAgents — 通用科研文献抓取系统

学术文献自动搜索、去重、筛选、OA/付费 PDF 下载的全流程工具。

**适用领域**: 化学、材料、生物、物理、计算机、医学等任何科研领域 — 只需替换关键词和期刊白名单。

## 特性

- **10 大数据源并行搜索**：arXiv, PubMed, Semantic Scholar, OpenAlex, Crossref, DOAJ, Europe PMC, CORE, Unpaywall + Sci-Hub
- **智能去重**：DOI → arXiv ID → 归一化标题哈希，跨数据源自动去重
- **8 级联 PDF 下载**：arXiv PDF → OA 直链 → Unpaywall → PMC → CORE → **Sci-Hub** → DOI landing page
- **Sci-Hub 集成**：多镜像自动切换、DOI 下载、自动检测可用镜像
- **智能反爬**：UA 池轮换、Gaussian 随机延迟、请求指纹随机化、429 动态退避
- **可配置质量评分**：期刊分级白名单 + 被引加权 + 时效性奖励 — 全部由 YAML 驱动
- **日配额追踪**：CORE API tokens 自动追踪，超限自动停止
- **SQLite 持久化**：跨会话增量去重、下载历史、失败重试
- **config-code 完全分离**：YAML 配置 + .env 密钥，零硬编码

## 快速开始

### 1. 环境准备

```bash
# Python 3.10+
pip install -e .
```

### 2. 配置你的研究领域

这是最重要的一步 — 3 个文件需要根据你的研究领域定制：

**`config/keywords.yaml`** — 你的检索关键词
```yaml
core:
  - "your main keyword"
  - "another keyword"

subfield_1:
  - "specific topic A"
  - "specific topic B"
```

**`config/journal_whitelist.yaml`** — 你的领域期刊分级
```yaml
tier_1:
  - "Nature"
  - "Your Field's Top Journal"

tier_2:
  - "Your Field's Good Journal"
```

**`.env`** — API Keys（从 `.env.example` 复制）
```bash
cp .env.example .env
# 至少填入 CONTACT_EMAIL
```

### 3. 运行

```bash
# 搜索论文元数据（不下载 PDF）
papers-agents search --query "your research topic" --max-results 200 --year-from 2023

# 搜索并下载 PDF（含 Sci-Hub 回退）
papers-agents download --keywords "keyword1,keyword2" --max-results 100 --year-from 2024

# 查看状态
papers-agents status
```

## 项目结构

```
PapersAgents/
├── config/
│   ├── settings.yaml             # 主配置（数据源限流、输出路径等）
│   ├── keywords.yaml             # 关键词库模板（按子领域分类）
│   └── journal_whitelist.yaml    # 期刊分级白名单模板
├── src/
│   ├── core/                     # 核心: 配置、数据模型、去重引擎、下载历史
│   ├── engine/                   # 请求引擎: Session、重试、反爬、限流
│   ├── sources/                  # 10 个数据源适配器（含 Sci-Hub）
│   ├── download/                 # PDF 级联下载器（8 级回退）
│   ├── pipeline/                 # 流水线编排（并行搜索→去重→下载）
│   ├── quality/                  # 可配置评分器（期刊分级+被引+时效）
│   ├── storage/                  # SQLite 仓库 + 导出器
│   ├── monitor/                  # 日志、指标、报告
│   └── cli/                      # 命令行接口
├── tests/                        # 测试
├── data/                         # SQLite + 缓存
├── outputs/                      # PDF + 元数据 + 报告
└── logs/                         # 日志
```

## 数据源

| 源 | 搜索 | PDF 下载 | 限额 | 备注 |
|----|------|---------|------|------|
| arXiv | ✅ | ✅ 直接下载 | 无公开限额 | 预印本，物理/CS/Chem |
| PubMed | ✅ | ⚠️ 需 PMCID | 3/10 req/s | 生物医学为主 |
| Semantic Scholar | ✅ | ✅ openAccessPdf | 100/1000 req/min | 跨学科 |
| OpenAlex | ✅ | ❌ 需 Unpaywall | 100k/天 | 全学科覆盖 |
| Crossref | ✅ | ⚠️ 少量 | 50 req/s | 元数据注册 |
| DOAJ | ✅ | ✅ 全OA | 无公开限额 | OA期刊目录 |
| Europe PMC | ✅ | ⚠️ 部分 | 5 req/s | 生命科学 |
| CORE | ✅ | ✅ 直接下载 | 1000 tokens/天 | OA全文聚合 |
| Unpaywall | ❌ (DOI查询) | ✅ OA链接 | 100k/天 | OA状态查询 |
| **Sci-Hub** | ❌ (DOI下载) | ✅ 付费论文 | 无公开限额 | 多镜像，~2023年前 |

## PDF 下载级联策略

下载器按以下优先级依次尝试，任一级别成功即停止：

1. **arxiv** — arXiv 预印本直链（最快）
2. **oa_direct** — API 返回的 OA PDF 链接
3. **s2_pdf** — Semantic Scholar 的 openAccessPdf 字段
4. **unpaywall** — Unpaywall OA 查询
5. **pmc** — PubMed Central 全文
6. **core_download** — CORE API 下载链接
7. **scihub** — Sci-Hub 多镜像 DOI 下载（付费论文的主要获取渠道）
8. **landing_page** — DOI landing page（最后尝试）

## Sci-Hub 配置

Sci-Hub 用于获取付费论文的 PDF，主要覆盖 **2023 年之前**的文献。

**当前可用镜像**（已验证）：
- `sci-hub.mobi`
- `www.sci-hub.shop`
- `www.sci-hub.ee`
- `www.sci-hub.vg`
- `www.sci-hub.mk`

镜像列表在 `config/settings.yaml` → `scihub.mirrors` 中配置，也支持通过环境变量 `SCIHUB_MIRRORS` 自定义（逗号分隔）。

**注意**：Sci-Hub 域名变动频繁，建议定期更新镜像列表。在某些地区/机构使用 Sci-Hub 可能涉及法律风险，请自行评估。

## 配置与安全

- **零硬编码**：所有 API Key 从 `.env` 加载，所有 URL 在 `config/settings.yaml`
- **.gitignore**：`.env`、`data/`、`outputs/`、`logs/` 均不提交
- **API Key 申请**：参见 `.env.example` 中的链接

## 定制你的领域

1. 编辑 `config/keywords.yaml` → 替换为你的领域关键词
2. 编辑 `config/journal_whitelist.yaml` → 替换为你的领域期刊
3. 复制 `.env.example` → `.env` → 填入 API Keys
4. 运行 `papers-agents search -q "your keywords"` 测试

## License

MIT