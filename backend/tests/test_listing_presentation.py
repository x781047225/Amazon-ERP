from copy import deepcopy
from app.listing_presentation import chinese_schema
from app.listing_editor import editor_fields
from types import SimpleNamespace


def test_annotations_translate_without_touching_options_values_or_constraints():
    native = {'title': 'カスタマーパッケージタイプ', 'description': 'フラストレーションフリーパッケージ', 'type': 'array', 'minItems': 1,
              'items': {'type': 'object', 'properties': {'value': {'title': 'Value', 'type': 'string', 'enum': ['standard', 'ffp'], 'enumNames': ['Standardverpackung', 'Frustrationsfreie Verpackung'], 'default': 'standard', 'examples': ['Character']},
              'string_value': {'title': 'Coated Outside Diameter', 'type': 'string'}}},
              'allOf': [{'then': {'properties': {'lace_color': {'title': 'Farbe der Spitze', 'enum': ['Rot'], 'enumNames': ['Rot']}}}}]}
    before = deepcopy(native)
    out = chinese_schema(native, 'customer_package_type')
    assert native == before
    assert out['title'] == '客户包装类型'
    assert '包装' in out['description']
    assert out['items']['properties']['value']['title'] == '内容'
    assert out['items']['properties']['string_value']['title'] == '包覆后外径'
    assert out['allOf'][0]['then']['properties']['lace_color']['title'] == '蕾丝颜色'
    def strip(n):
        if isinstance(n, dict): return {k: strip(v) for k, v in n.items() if k not in ('title', 'description')}
        if isinstance(n, list): return [strip(v) for v in n]
        return n
    assert strip(out) == strip(native)
    assert out['items']['properties']['value']['enumNames'] == ['Standardverpackung', 'Frustrationsfreie Verpackung']


def test_existing_template_is_localized_in_editor_without_rewriting_reference():
    prop = {'title': 'カスタマーパッケージタイプ', 'type': 'array', 'items': {'type': 'object', 'properties': {'value': {'title': 'Value', 'type': 'string', 'enum': ['Standardverpackung']}}}}
    row = SimpleNamespace(attributes={}, marketplace='DE', template_error=None, catalog_data={'attributes': {'customer_package_type': [{'value': '[MÖGLICH] Flat Free Package (FFP) oder gleichwertig', 'language_tag': 'de_DE'}]}})
    template = SimpleNamespace(schema_data={'properties': {'customer_package_type': prop}}, groups={})
    field = editor_fields(row, template)[0]
    assert field['label'] == '客户包装类型'
    assert field['schema']['items']['properties']['value']['title'] == '内容'
    assert field['reference'] == row.catalog_data['attributes']['customer_package_type']
    assert field['value'] == []
    assert prop['title'] == 'カスタマーパッケージタイプ'


def test_existing_chinese_name_is_preserved():
    assert chinese_schema({'title': '系列商品'}, 'collection_item')['title'] == '系列商品'
