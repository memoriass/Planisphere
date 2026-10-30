# 本地 WD ViT Tagger v3 模型维护

来源为 [SmilingWolf 官方模型卡](https://huggingface.co/SmilingWolf/wd-vit-tagger-v3)，许可 Apache-2.0。固定官方 `v2.0` tag 对应 commit `1a42a2f7fa13f005a8a040d0a68e16523865f562`；`model.onnx` SHA-256 `35f23693620b668f4d53fd3c62bf65e40af739bc52c7eb0fbc49258b58d065b6`，`selected_tags.csv` SHA-256 `298633d94d0031d2081c0893f29c82eab7f0df00b08483ba8f29d1e979441217`。两者必须来自同一 revision；运行时校验文件哈希、ONNX 输出维度和 CSV 行数，不接受浮动 `main` 权重。模型文件放在 `.runtime/wd-vit-tagger-v3/<commit>/`，由 `.gitignore` 排除，绝不提交仓库。可将目录通过 `GALLERY_WD_MODEL_DIR` 指向同样包含这两个文件的受控位置。

依赖见根目录 `pyproject.toml`／`uv.lock` 的 NumPy 与 `onnxruntime`。模型输入是 `[batch,448,448,3]` float32；官方 [ONNX 演示代码](https://huggingface.co/spaces/SmilingWolf/wd-tagger/blob/main/app.py) 先把 alpha 合成白底，居中补白成正方形，以 bicubic 缩至模型尺寸，再把 RGB 转 BGR。`local_tagger.py` 按此处理**推理副本**，原始 PNG、透明度及衍生图不改；只用 `CPUExecutionProvider`、单工作通道与最多两个 CPU intra-op 线程。若模型缺失、文件不符或推理失败，任务标记失败并显示原因类型，不生成空候选冒充成功。

CSV `category=0` 仅映射一般候选，`category=4` 映射角色候选；`category=9` 的 rating 不进入标签审批或可见性规则。默认一般阈值 0.35、角色阈值 0.85，每张最多 30 项；阈值与上限来自独立策略，输出 `score` 是模型分数而非正确率。批准后的名称走既有 TagName 别名归一及 Tag/PostTag 关系，一般标签使用当前默认类别，角色标签使用现有角色类别或受控新建单个「角色」类别；不从模型输出推断版权、作者或标签蕴含关系。元数据补全 `/admin/metadata` 不调用该模型。

本机 2026-10-26 演示中，透明原图 67 与 JPEG 原图 72 仅作只读来源；私密相册 125 的新媒体 629、630 分别为副本。模型 CPU 任务分别耗时 2379 ms、1055 ms，产生 30、29 个候选。人工批准了 629 的 `1girl`／`black_hair` 和 630 的 `1girl`／`red_hair`／`lava`，拒绝了 630 的 `character_name`。手动为正式 `red_hair` 标签维护演示别名 `scarlet_hair`。原图 67、72 的 PostTag 均为空，公开搜索与匿名标签建议不显示私密副本。
