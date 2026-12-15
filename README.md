# Skill Manager 技能市场仓库模板

把本目录内容作为新建 GitHub 仓库的初始内容推送，默认分支用 `main`。App 默认市场地址是 `https://github.com/clxzl/skill-market`，在「设置 › 技能市场」可改成你的 `owner/repo`。

## 结构

- `skills/<名称>/SKILL.md`：技能本体，每个技能一个目录
- `index.json`：App 读取的市场索引，由 GitHub Action 在合并到 `main` 后自动重建，不要手改
- `scripts/build-index.mjs`：索引生成脚本（校验符号链接、文件数 200、总大小 5 MB、必须包含 SKILL.md）

## 发布方式

1. 在 App 的「技能库 › 技能详情」点「发布到市场」，App 自动 fork / 建分支并创建 PR；
2. 或手动复制技能目录到 `skills/<名称>/` 后提 PR。

审核合并后 Action 自动更新 `index.json`，其他人即可在「技能市场」看到并安装。

SKILL.md 的 frontmatter 支持 `description`、`category`、`author`（缺省 author 取该目录最后一次提交的作者）。
