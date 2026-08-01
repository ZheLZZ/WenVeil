from __future__ import annotations

from dataclasses import asdict, dataclass, field

from lxml import etree

from wenveil.docx.part_discovery import NS
from wenveil.docx.xml_scanner import ScanResult


REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
MC_NS = "http://schemas.openxmlformats.org/markup-compatibility/2006"


@dataclass
class RiskReport:
    xml_part_count: int = 0
    text_part_count: int = 0
    segment_count: int = 0
    character_count: int = 0
    table_count: int = 0
    header_footer_count: int = 0
    footnote_endnote_count: int = 0
    comment_count: int = 0
    image_count: int = 0
    embedded_object_count: int = 0
    ole_object_count: int = 0
    chart_count: int = 0
    smartart_count: int = 0
    textbox_count: int = 0
    hyperlink_count: int = 0
    content_control_count: int = 0
    revision_insert_count: int = 0
    revision_delete_count: int = 0
    deleted_text_count: int = 0
    custom_xml_count: int = 0
    macro_part_count: int = 0
    external_link_count: int = 0
    legacy_content_count: int = 0
    unparseable_xml_parts: list[str] = field(default_factory=list)
    unknown_text_parts: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def has_revisions(self) -> bool:
        return bool(
            self.revision_insert_count
            or self.revision_delete_count
            or self.deleted_text_count
        )

    @property
    def has_macros_or_abnormal_parts(self) -> bool:
        return bool(
            self.macro_part_count
            or self.unparseable_xml_parts
            or self.unknown_text_parts
        )

    def to_dict(self) -> dict[str, object]:
        data = asdict(self)
        data["has_revisions"] = self.has_revisions
        data["has_macros_or_abnormal_parts"] = self.has_macros_or_abnormal_parts
        return data


def detect_risks(entries: dict[str, bytes], scan: ScanResult) -> RiskReport:
    report = RiskReport(
        xml_part_count=sum(name.lower().endswith(".xml") for name in entries),
        text_part_count=len(scan.parts),
        segment_count=len(scan.segments),
        character_count=scan.character_count,
        image_count=sum(name.startswith("word/media/") for name in entries),
        embedded_object_count=sum(name.startswith("word/embeddings/") for name in entries),
        chart_count=sum(name.startswith("word/charts/") for name in entries),
        smartart_count=sum(name.startswith("word/diagrams/") for name in entries),
        custom_xml_count=sum(name.startswith("customXml/") for name in entries),
        macro_part_count=sum(
            "vba" in name.lower() or "macro" in name.lower()
            for name in entries
        ),
        unparseable_xml_parts=sorted(scan.parse_errors),
        unknown_text_parts=sorted(
            part.descriptor.name
            for part in scan.parts.values()
            if not part.descriptor.known and part.descriptor.text_node_count
        ),
    )

    parser = etree.XMLParser(resolve_entities=False, no_network=True, recover=False)
    for name, data in entries.items():
        if not name.lower().endswith((".xml", ".rels")):
            continue
        try:
            root = etree.fromstring(data, parser=parser)
        except etree.XMLSyntaxError:
            if name not in report.unparseable_xml_parts:
                report.unparseable_xml_parts.append(name)
            continue
        report.table_count += int(root.xpath("count(.//w:tbl)", namespaces=NS))
        report.textbox_count += int(
            root.xpath("count(.//w:txbxContent)", namespaces=NS)
        )
        report.hyperlink_count += int(
            root.xpath("count(.//w:hyperlink)", namespaces=NS)
        )
        report.content_control_count += int(root.xpath("count(.//w:sdt)", namespaces=NS))
        report.revision_insert_count += int(root.xpath("count(.//w:ins)", namespaces=NS))
        report.revision_delete_count += int(root.xpath("count(.//w:del)", namespaces=NS))
        report.deleted_text_count += int(root.xpath("count(.//w:delText)", namespaces=NS))
        report.ole_object_count += int(root.xpath("count(.//*[local-name()='OLEObject'])"))
        report.legacy_content_count += int(
            root.xpath("count(.//mc:AlternateContent)", namespaces={"mc": MC_NS})
        )
        if name.endswith(".rels"):
            report.external_link_count += int(
                root.xpath(
                    "count(.//r:Relationship[@TargetMode='External'])",
                    namespaces={"r": REL_NS},
                )
            )

    report.header_footer_count = sum(
        part.descriptor.kind in {"header", "footer"} for part in scan.parts.values()
    )
    report.footnote_endnote_count = sum(
        part.descriptor.kind in {"footnotes", "endnotes"}
        for part in scan.parts.values()
    )
    comments_part = scan.parts.get("word/comments.xml")
    if comments_part:
        report.comment_count = len(comments_part.tree.xpath("//w:comment", namespaces=NS))

    if report.image_count:
        report.warnings.append(
            f"发现 {report.image_count} 张图片，图片中的文字不会被扫描。"
        )
    if report.embedded_object_count:
        report.warnings.append(
            f"发现 {report.embedded_object_count} 个嵌入对象，嵌入文件内容不会被扫描。"
        )
    if report.ole_object_count:
        report.warnings.append(
            f"发现 {report.ole_object_count} 个 OLE 对象，其内部内容不会被扫描。"
        )
    if report.chart_count or report.smartart_count:
        report.warnings.append(
            f"发现 {report.chart_count} 个图表部件和 {report.smartart_count} 个 SmartArt 部件，图形内部非 w:t 文字不会被扫描。"
        )
    if report.textbox_count:
        report.warnings.append(
            f"发现 {report.textbox_count} 个文本框；其中以 w:t 保存的文字已纳入扫描。"
        )
    if report.has_revisions:
        report.warnings.append(
            "发现修订记录，删除文字和历史修订内容可能仍含敏感信息；删除文字未纳入普通可见文本。"
        )
    if report.comment_count:
        report.warnings.append(f"发现 {report.comment_count} 条批注，批注文字已纳入扫描。")
    if report.external_link_count:
        report.warnings.append(
            f"发现 {report.external_link_count} 个外部链接关系，外部目标内容不会被扫描。"
        )
    if report.macro_part_count:
        report.warnings.append(
            f"发现 {report.macro_part_count} 个宏相关可疑部件；本工具不会执行或修改宏。"
        )
    if report.custom_xml_count:
        report.warnings.append(
            f"发现 {report.custom_xml_count} 个自定义 XML 部件，其内容未作为普通 Word 可见文字扫描。"
        )
    if report.unparseable_xml_parts:
        report.warnings.append("存在无法解析的 XML 部件，生成前必须复核。")
    if report.unknown_text_parts:
        report.warnings.append(
            "发现非标准 Word 文字部件，已谨慎纳入扫描并标记风险。"
        )
    return report
