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
