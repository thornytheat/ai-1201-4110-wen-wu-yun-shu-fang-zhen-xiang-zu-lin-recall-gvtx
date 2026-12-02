> 本地环境准备见 [RUNNING.md](RUNNING.md)。当前执行环境不提供 Docker，不要先尝试 `docker compose`。

# 文物运输防震箱租赁召回

展务运输协调员维护防震运输箱租赁履约单元，生成通过内尺寸和档期校验的租箱候选。展务协调员登记展品三边长度和是否可旋转，查找衬垫占位后仍可使用的周转箱。

## 快速运行

在工程根目录执行以下命令。Python 使用 3.11，运行只需要标准库。

```sh
PYTHONPATH=src python3 -m crate_hire demo
PYTHONPATH=src python3 -m crate_hire seed
PYTHONPATH=src python3 -m crate_hire request sample_data/request.json
PYTHONPATH=src python3 -m unittest
```

`demo` 单次输出正常请求、增量变更、异常结果和回滚结果，使用临时目录。演示查询为 `transit box minimum:1.1m`。衬垫厚度缺失时，候选不会被提交为可租。

容器启动后可查看服务状态及当前发布版。

```sh
docker compose up -d --build
curl -sf http://127.0.0.1:18209/healthz
curl -sf http://127.0.0.1:18209/routes
curl -sf http://127.0.0.1:18209/api/crates/availability \
  -H 'Content-Type: application/json' --data-binary @sample_data/request.json
```

`seed`、`request`、`publish`、`rollback`、`health`、`routes`、`serve` 可通过 `python3 -m crate_hire --help` 查看。`--db` 指定持久化位置，默认 `var/catalog.json`。Compose 数据存放在命名卷中，重建服务容器后仍有效。支持具备 pytest 的环境直接执行 `pytest -q`。

## 使用说明

- [接口、数据和发布约定](docs/SPEC.md)
- [业务模块与边界操作](docs/DEPTH.md)
- [实际演练步骤](docs/OPERATIONS.md)
- [维护时的隐私与权限约定](docs/ACCESS.md)
