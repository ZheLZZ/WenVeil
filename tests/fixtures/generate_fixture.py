from __future__ import annotations

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Default Extension="png" ContentType="image/png"/>
  <Default Extension="xlsx" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/header1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>
  <Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>
  <Override PartName="/word/footnotes.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml"/>
  <Override PartName="/word/endnotes.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.endnotes+xml"/>
  <Override PartName="/word/comments.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml"/>
</Types>"""

ROOT_RELS = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>"""

DOCUMENT_RELS = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rIdHyper" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" Target="https://example.com" TargetMode="External"/>
  <Relationship Id="rIdHeader" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header" Target="header1.xml"/>
  <Relationship Id="rIdFooter" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer1.xml"/>
  <Relationship Id="rIdImage" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/image1.png"/>
  <Relationship Id="rIdEmbed" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/package" Target="embeddings/sheet1.xlsx"/>
</Relationships>"""

DOCUMENT_XML = f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="{W}" xmlns:r="{R}" xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office" xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">
  <w:body>
    <w:p>
      <w:r><w:rPr><w:rFonts w:eastAsia="宋体"/></w:rPr><w:t>张</w:t></w:r>
      <w:r><w:rPr><w:b/><w:sz w:val="28"/></w:rPr><w:t>三</w:t></w:r>
      <w:r><w:rPr><w:color w:val="FF0000"/></w:rPr><w:t>先生在</w:t></w:r>
      <w:r><w:t>虚构市示例</w:t></w:r><w:r><w:t>科技有限公司任职。</w:t></w:r>
    </w:p>
    <w:p><w:r><w:t>张三联系张三，电话10000000000。</w:t></w:r></w:p>
    <w:tbl><w:tr><w:tc><w:p><w:r><w:t>表格地址：虚构市示例区测试路88号</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
    <w:p><w:hyperlink r:id="rIdHyper"><w:r><w:t>超链接中的李四</w:t></w:r></w:hyperlink></w:p>
    <w:p><w:r><w:t>图形：</w:t></w:r><w:r><w:pict><v:shape><v:textbox><w:txbxContent><w:p><w:r><w:t>文本框中的王五</w:t></w:r></w:p></w:txbxContent></v:textbox></v:shape></w:pict></w:r></w:p>
    <w:p><w:ins w:id="1"><w:r><w:t>新增赵六</w:t></w:r></w:ins><w:del w:id="2"><w:r><w:delText>已删除孙七</w:delText></w:r></w:del></w:p>
    <w:sdt><w:sdtContent><w:p><w:r><w:t>内容控件示例项目甲</w:t></w:r></w:p></w:sdtContent></w:sdt>
    <w:p><w:r><w:object><v:shape/><o:OLEObject/></w:object></w:r></w:p>
    <w:p><mc:AlternateContent><mc:Choice Requires="w"><w:r><w:t>兼容内容周八</w:t></w:r></mc:Choice></mc:AlternateContent></w:p>
    <w:sectPr><w:headerReference r:id="rIdHeader"/><w:footerReference r:id="rIdFooter"/></w:sectPr>
  </w:body>
</w:document>"""


def _simple_part(root_name: str, body: str) -> str:
    return f"""<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:{root_name} xmlns:w="{W}">{body}</w:{root_name}>"""


def create_complex_docx(path: str | Path) -> Path:
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    entries: dict[str, bytes] = {
        "[Content_Types].xml": CONTENT_TYPES.encode(),
        "_rels/.rels": ROOT_RELS.encode(),
        "word/document.xml": DOCUMENT_XML.encode(),
        "word/_rels/document.xml.rels": DOCUMENT_RELS.encode(),
        "word/header1.xml": _simple_part(
            "hdr", "<w:p><w:r><w:t>页眉公司甲</w:t></w:r></w:p>"
        ).encode(),
        "word/footer1.xml": _simple_part(
            "ftr", "<w:p><w:r><w:t>页脚张三</w:t></w:r></w:p>"
        ).encode(),
        "word/footnotes.xml": _simple_part(
            "footnotes",
            '<w:footnote w:id="1"><w:p><w:r><w:t>脚注李四</w:t></w:r></w:p></w:footnote>',
        ).encode(),
        "word/endnotes.xml": _simple_part(
            "endnotes",
            '<w:endnote w:id="1"><w:p><w:r><w:t>尾注王五</w:t></w:r></w:p></w:endnote>',
        ).encode(),
        "word/comments.xml": _simple_part(
            "comments",
            '<w:comment w:id="0"><w:p><w:r><w:t>批注赵六</w:t></w:r></w:p></w:comment>',
        ).encode(),
        "word/media/image1.png": b"not-a-real-image",
        "word/embeddings/sheet1.xlsx": b"not-a-real-xlsx",
        "word/charts/chart1.xml": b'<?xml version="1.0"?><chart/>',
        "word/diagrams/data1.xml": b'<?xml version="1.0"?><diagram/>',
        "word/vbaProject.bin": b"suspicious-macro-placeholder",
        "word/glossary/document.xml": _simple_part(
            "glossaryDocument", "<w:p><w:r><w:t>未知文字部件钱九</w:t></w:r></w:p>"
        ).encode(),
        "customXml/item1.xml": b'<?xml version="1.0"?><root><value>custom</value></root>',
    }
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return output


if __name__ == "__main__":
    create_complex_docx(Path(__file__).with_name("sample_complex.docx"))
