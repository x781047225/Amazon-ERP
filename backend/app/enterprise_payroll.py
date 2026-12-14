"""Monthly payroll calculations and private Chinese PDF rendering."""
from decimal import Decimal, ROUND_HALF_UP
from io import BytesIO

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen.canvas import Canvas

FONT = 'STSong-Light'
pdfmetrics.registerFont(UnicodeCIDFont(FONT))


def money(amount):
    return format(Decimal(amount).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP), 'f')


def render_pdf(statement):
    stream = BytesIO()
    pdf = Canvas(stream, pagesize=A4)
    pdf.setTitle('月度工资条')

    def text(x, y, value, size=11, color='#263d39', right=False):
        pdf.setFillColor(HexColor(color))
        pdf.setFont(FONT, size)
        (pdf.drawRightString if right else pdf.drawString)(x, y, value)

    text(44, 775, '月度工资条', 21)
    text(550, 776, statement['month'], 16, right=True)
    for i, value in enumerate((statement['company'], statement['employee'])):
        for line in range(3):
            text(44, 743 - 48*i - 14*line, value[line*43:(line+1)*43])
    text(44, 644, '加班 %s 小时      缺勤 %s 小时' % (statement['overtime_hours'], statement['absence_hours']))
    text(550, 644, '单位  人民币元', right=True)
    y = 610
    for i, item in enumerate(statement['lines']):
        if item['total'] or i % 2 == 0:
            pdf.setFillColor(HexColor('#e0f3ec' if item['total'] else '#f5f8f7'))
            pdf.rect(40, y-8, 515, 25, fill=1, stroke=0)
        text(51, y, item['label'], 12)
        text(542, y, item['amount'], 12, right=True)
        y -= 26
        if item.get('display_only') and item['label']=='公司社保（仅展示）':
            breakdown = statement.get('insurance_breakdown')
            if not breakdown:
                text(60, y, '本月未录入分险种明细', 10, '#60776e')
                y -= 22
                continue
            text(60, y, '社保明细（元）', 10, '#247763')
            text(360, y, '个人承担', 10, '#247763', right=True)
            text(530, y, '公司承担（仅展示）', 10, '#247763', right=True)
            for row in breakdown:
                y -= 19
                text(60, y, row['label'], 10)
                text(360, y, row['employee'] or '—', 10, right=True)
                text(530, y, row['company'] or '—', 10, right=True)
            y -= 28
    pdf.showPage()
    pdf.save()
    return stream.getvalue()


# Resident wage withholding, 国家税务总局公告 2018 年第 61 号，预扣率表一
BRACKETS = [(960000,45,181920), (660000,35,85920), (420000,30,52920),
            (300000,25,31920), (144000,20,16920), (36000,10,2520), (0,3,0)]


def withholding(base, paid, relief):
    rate, quick = next((rate, quick) for lower, rate, quick in BRACKETS if base > lower) if base > 0 else (3, 0)
    tax = Decimal(money(max(Decimal(0), base * rate / 100 - quick - relief - paid)))
    return tax, rate, quick


def compute_payroll(source, inputs):
    salary = Decimal(source['salary'])
    hours = inputs.overtime_hours_override
    if hours is None:
        hours = Decimal(source['overtime_hours'])
    overtime = inputs.overtime_pay_override
    if overtime is None:
        overtime = Decimal(money(hours * inputs.overtime_rate))
    absence = inputs.absence_override
    if absence is None:
        absence = Decimal(money(salary * Decimal(source['absence_hours']) / inputs.expected_hours))
    full = bool(source['days'] and source['late_count'] <= 3 and
                Decimal(source['actual_hours']) >= inputs.expected_hours)
    bonus = inputs.attendance_bonus if full else Decimal(0)
    gross = salary + overtime - absence + inputs.peak + inputs.heat + inputs.holiday + inputs.other + bonus
    social = Decimal(source['social'])
    housing = Decimal(source['housing'])
    prior = source['prior']
    base = (Decimal(prior['base']) + gross - social - housing - inputs.exempt
            - inputs.deductions - inputs.allowance)
    paid = Decimal(prior['paid'])
    relief = Decimal(prior['relief']) + inputs.relief
    tax, rate, quick = withholding(base, paid, relief)
    net = gross - social - housing - tax - inputs.other_deduction
    items = [
        ('基本薪资', salary), ('加班工资', overtime), ('缺勤扣款', -absence),
        ('旺季补贴', inputs.peak), ('高温补贴', inputs.heat), ('节日补贴', inputs.holiday),
        ('其他补贴', inputs.other), ('全勤奖', bonus), ('应发工资', gross), ('社保（个人）', -social),
        ('公积金（个人）', -housing), ('其他扣款', -inputs.other_deduction), ('代扣个税', -tax), ('实发工资', net),
    ]
    lines = []
    for label, value in items:
        lines.append(dict(label=label, amount=money(value or 0), total=label in ('应发工资','实发工资')))
        if label == '社保（个人）':
            company_share = source.get('social_company')
            lines.append(dict(label='公司社保（仅展示）', display_only=True, total=False,
                              amount=money(company_share) if company_share is not None else '—'))
    return {**source, 'overtime_hours': money(hours), 'inputs': inputs.model_dump(mode='json'),
            'full': full, 'bonus': money(bonus), 'gross': money(gross),
            'overtime': money(overtime), 'absence': money(absence),
            'cumulative': {'base': money(base), 'paid': money(paid + tax), 'relief': money(relief)},
            'tax_rate': rate, 'quick': quick, 'tax': money(tax), 'net': money(net),
            'lines': lines}
