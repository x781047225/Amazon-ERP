"""Chinese editor annotations only; Amazon values and validation remain untouched."""
import copy,re

ATTRIBUTE_NAMES = {
    'customer_package_type': '客户包装类型',
    'ghs': 'GHS 化学品危害信息',
    'shape_variant_name': '形状变体名称',
    'collection_item': '系列商品',
    'lace_color': '蕾丝颜色',
    'plastic_type': '塑料类型',
    'lamination_type': '覆膜类型',
    'character': '角色',
    'wig_cap_type': '假发帽类型',
    'ceramic_type': '陶瓷类型',
    'quality_grade': '质量等级',
}
TITLE_NAMES = {
    'カスタマーパッケージタイプ': '客户包装类型',
    'Adhesive Type': '胶粘剂类型',
    'Artwork Orientation': '画作方向',
    'Ceramic Type': '陶瓷类型',
    'Character': '角色',
    'Collection Item': '系列商品',
    'GPS': 'GPS 定位功能',
    'GHS': 'GHS 化学品危害信息',
    'Grommet Material': '孔眼环材质',
    'Lace Color': '蕾丝颜色',
    'Couleur du lace': '蕾丝颜色',
    'Farbe der Spitze': '蕾丝颜色',
    'Lamination Type': '覆膜类型',
    'Plastic Type': '塑料类型',
    'Quality Grade': '质量等级',
    'Shape': '形状',
    'Shape Variant Name': '形状变体名称',
    'Value': '内容',
    'Wig Cap Type': '假发帽类型',
    'Bare Outside Diameter': '未包覆外径',
    'Coated Outside Diameter': '包覆后外径',
}
DESCRIPTION_NAMES = {
    'フラストレーションフリーパッケージ': '描述商品的包装类型，例如标准包装或易开包装。请按实际包装选择；目录参考值不代表已取得包装认证。',
}
# These contain product data rather than schema annotations. Never translate them.
DATA_KEYS = {'enum', 'enumNames', 'const', 'default', 'examples'}


def chinese_schema(schema, attribute_key=None):
    """Return a presentation copy, including nested and conditional field names."""
    def walk(node, key=None):
        if isinstance(node, list):
            return [walk(part, key) for part in node]
        if not isinstance(node, dict):
            return copy.deepcopy(node)
        out = {}
        for name, value in node.items():
            if name in DATA_KEYS:
                out[name] = copy.deepcopy(value)
            elif name in ('properties', 'patternProperties', '$defs', 'definitions', 'dependentSchemas') and isinstance(value, dict):
                out[name] = {field: walk(part, field) for field, part in value.items()}
            elif name == 'title':
                out[name] = TITLE_NAMES.get(value, value)
            elif name == 'description':
                out[name] = DESCRIPTION_NAMES.get(value, value)
            else:
                out[name] = walk(value)
        title = out.get('title', '')
        if key in ATTRIBUTE_NAMES and (not re.search('[\u4e00-\u9fff]', title) or re.search('[\u3040-\u30ff]', title)):
            out['title'] = ATTRIBUTE_NAMES[key]
        return out
    return walk(schema, attribute_key)
