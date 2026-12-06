# 通拍 · 社区室内乐同曲编制换谱会签

纸港社区室内乐团由一名排练统筹、三名常驻分谱员和轮值听评人组成。原来用 `纸港排练选谱排序.csv` 收同曲不同编制，分谱与授权窗口另作纸记。评审可靠度不同，只有拟定乐器也常被当作实际到位，旧借谱确认可能过期。通拍关联原作编制、听评可靠度、真实声部分工和实际授权回执。演示为自制的虚构曲名与引用，项目只存元数据。

## 启动

```bash
cp .env.example .env
docker compose up -d --build --wait
docker compose exec -T backend python -m scripts.seed_demo
curl -fsS http://localhost:18668/health
```

网关、FastAPI、数据库为 18668/19668/18168，另有 worker 和 Redis。OpenAPI 在 `/openapi.json`。本地装后端依赖，配置 `PROJECT_ID`、`DATABASE_URL`、`REDIS_URL`、`JWT_SECRET`，运行 `uvicorn main:app` 和 `python -m core.queue_worker`。领域文件与 SQL 分别位于 backend 中 domain 与 migrations。种子含一首原作练习、两种编制和三条听评标定。MIT License。

主管 `admin / admin-wangxu-demo` 录版本、借谱权和独立签发；排练员 `operator / operator-wangxu-demo` 收真实听票、实到声部和分谱回执；观察员 `viewer / viewer-wangxu-demo` 核单。经 `/auth/login` 获取 JWT Bearer。

## 排练流程

1. 18:00 读取虚构曲 `PIECE-HARBOR` 的三声版本 `ED-SHORT` 和 `ED-ROOM`。
2. 18:15 锁定本次候选和旋律、中声、低声部，记录排练日期。
3. 18:25 收两位听评者的完整排序，依据历史成对次序一致度做加权 Borda。
4. 18:35 来了新听票，旧结果只能供查，重跑模型后才可选版本。
5. 18:45 真实分谱员确认实际乐手与所选版本的逐声回执。缺低声时拒绝冻结。
6. 19:00 检查写明所选编制和覆盖演出时间的借谱凭证。未覆盖排练时点仍拒。
7. 19:10 补授权后由独立统筹签发本次换谱册。

历史参照成对一致率以 Beta(1,1) 先验平滑，实时排序权重为 0.25+0.75×可靠度。对所有候选加权 Borda，确定性并列排序，保留票修订及数据摘要。声部枚举在 `scores.py`；总谱打印、授权最新状态和声部到位分别由 `prints.py`、`scores.py` 和 `partbooks.py` 控制。

## 同晚多场配谱

多个排练组同晚借同一批物理分谱册时，由 `domain/allocations.py` 与纯函数规划器 `domain/allocation_planner.py` 统一裁决，表结构见 `migrations/040_score_allocations.sql`。

- **占谱口径**：物理分谱册按 `(版本, 声部)` 在 `part_copies` 登记（每个版本每个声部视为一本可外借的谱）。一场只有凑齐所选版本要求的全部声部、且这些谱当晚都还在库，才算占到谱；数据库唯一约束 `(copy_id, event_date)` 强制同一本谱同一晚只借给一场，`rehearsal_code` 唯一约束保证一场只配一次。
- **目标与并列裁决**：先最大化能开练的场数。场数相同时，把每场各版本的加权 Borda 除以本场最高分，折到 `[0,1]` 同一尺度：先比各场归一化听分之和（顾各场总分），再比最大遗憾 `1 − 归一化中选听分`（顾离自己首选让得最远的那场）；仍并列用确定性签名兜底，结果与请求顺序无关、可复算。
- **让位说明**：返回的 `decision.concessions` 写明每场让出了哪个首选版本、改接哪个版本，并在 `copy_beneficiaries` 逐本列出让出来的谱被哪一场、哪个版本拿走；`unserved` 区分被当晚更早批次借出阻塞（`blocked_by_earlier_lending`）与同批内冲突（`blocked_within_batch`）。
- **整单事务**：提交以 `event_date` 加咨询锁串行裁决。任一场无法凑齐即整单退回（HTTP 409），本单一本谱都不占，仅留 `status='rejected'` 的批次留痕可查；全部可服务才落 `accepted` 批次、借出套（`allocation_sets`）和逐声明细（`allocation_lines`）。
- **幂等与追溯**：单据按 `(event_date, 请求内容)` 生成 SHA-256 指纹，已接受单据重试时凭指纹取回原单（`outcome='replayed'`），不重复占谱；`GET /allocation-batches/{id}` 查单据与明细，`GET /part-copies/{copy_ref}/trail` 查每本谱各晚借给了哪场。

接口：`POST /part-copies`（admin 登记分谱册）、`GET /part-copies`、`GET /part-copies/{copy_ref}/trail`、`POST /allocation-batches`（operator/admin 提交配谱单）、`GET /allocation-batches/{id}`、`GET /allocation-batches?event_date=…`。

