# 测试 DOCX fixture

`generate_fixture.py` 使用标准库 `zipfile` 直接生成 `sample_complex.docx`，不依赖 Microsoft Word。pytest 默认在独立临时目录中生成 fixture，避免测试修改仓库样例。

手动生成：

```powershell
python tests\fixtures\generate_fixture.py
```
