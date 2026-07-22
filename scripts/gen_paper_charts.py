#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""生成论文所需的数据可视化图表"""
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import rcParams
import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

rcParams['font.sans-serif'] = ['SimHei', 'Microsoft YaHei']
rcParams['axes.unicode_minus'] = False

chart_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'result', 'paper_charts')
os.makedirs(chart_dir, exist_ok=True)

from app.db.database import get_db_context
from sqlalchemy import text

with get_db_context() as db:
    def _pick_company_code(abbr_list):
        """
        在别名/简称不一致时，优先选择数据覆盖更多的stock_code。
        """
        if not abbr_list:
            return None
        placeholders = ",".join([f":a{i}" for i in range(len(abbr_list))])
        params = {f"a{i}": abbr_list[i] for i in range(len(abbr_list))}
        q = text(
            f"SELECT stock_code, COUNT(*) AS cnt "
            f"FROM core_performance_indicators_sheet "
            f"WHERE stock_abbr IN ({placeholders}) "
            f"GROUP BY stock_code ORDER BY cnt DESC LIMIT 1"
        )
        row = db.execute(q, params).fetchone()
        return row[0] if row else None

    def _to_wan(v):
        if v is None:
            return None
        x = float(v)
        # 图表口径统一为万元；若明显是元口径则转万元。
        if abs(x) > 1e8:
            x = x / 10000.0
        return x

    # ========== 图1: 各公司2024FY营收排名Top15 ==========
    r = db.execute(text(
        "SELECT stock_abbr, total_operating_revenue "
        "FROM core_performance_indicators_sheet "
        "WHERE report_period = '2024FY' AND total_operating_revenue IS NOT NULL "
        "ORDER BY total_operating_revenue DESC LIMIT 15"
    )).fetchall()
    names = [row[0] for row in r]
    vals = [float(row[1]) if row[1] else 0 for row in r]
    fig, ax = plt.subplots(figsize=(10, 6))
    ax.barh(range(len(names)), vals, color='#4472C4', height=0.6)
    ax.set_yticks(range(len(names)))
    ax.set_yticklabels(names, fontsize=10)
    ax.set_xlabel('营业收入（万元）', fontsize=11)
    ax.set_title('2024年度主要中药上市公司营业收入排名', fontsize=13, fontweight='bold')
    ax.invert_yaxis()
    plt.tight_layout()
    plt.savefig(f'{chart_dir}/fig_revenue_ranking_2024.png', dpi=150, bbox_inches='tight')
    plt.close()
    print('Chart 1 done')

    # ========== 图2: 华润三九营收净利润趋势 ==========
    cr_code = _pick_company_code(['华润三九', '润三九', '999'])
    r = []
    if cr_code:
        r = db.execute(text(
            "SELECT report_period, total_operating_revenue, net_profit_10k_yuan "
            "FROM core_performance_indicators_sheet "
            "WHERE stock_code = :code AND report_period REGEXP '^[0-9]{4}FY$' "
            "ORDER BY report_period"
        ), {"code": cr_code}).fetchall()
    print(f"Chart2 source stock_code={cr_code}, rows={len(r)}")
    for row in r:
        print(f"  {row[0]} revenue={row[1]} profit={row[2]}")
    periods = [row[0] for row in r]
    revenue = [_to_wan(row[1]) for row in r]
    profit = [_to_wan(row[2]) for row in r]
    fig, ax1 = plt.subplots(figsize=(8, 5))
    rev_vals = [v if v is not None else 0 for v in revenue]
    ax1.bar(range(len(periods)), rev_vals, color='#4472C4', alpha=0.7, label='营业收入', width=0.4)
    ax2 = ax1.twinx()
    p_x = [i for i, v in enumerate(profit) if v is not None]
    p_y = [v for v in profit if v is not None]
    ax2.plot(p_x, p_y, 'o-', color='#ED7D31', linewidth=2, markersize=8, label='净利润')
    ax1.set_xticks(range(len(periods)))
    ax1.set_xticklabels(periods, fontsize=10)
    ax1.set_ylabel('营业收入（万元）', fontsize=10)
    ax2.set_ylabel('净利润（万元）', fontsize=10)
    ax1.set_title('华润三九年度营收与净利润变化趋势', fontsize=13, fontweight='bold')
    # 对缺失净利润点做视觉提示，避免误解为绘图失败
    for i, v in enumerate(profit):
        if v is None:
            ax2.scatter(i, 0, marker='x', color='gray', s=36, zorder=3)
    lines1, labels1 = ax1.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax1.legend(lines1+lines2, labels1+labels2, loc='upper left')
    plt.tight_layout()
    plt.savefig(f'{chart_dir}/fig_cr999_trend.png', dpi=150, bbox_inches='tight')
    plt.close()
    print('Chart 2 done')

    # ========== 图3: 2024FY ROE排名Top15 ==========
    r = db.execute(text(
        "SELECT stock_abbr, roe "
        "FROM core_performance_indicators_sheet "
        "WHERE report_period = '2024FY' AND roe IS NOT NULL "
        "ORDER BY roe DESC LIMIT 15"
    )).fetchall()
    names = [row[0] for row in r]
    roes = [float(row[1]) if row[1] else 0 for row in r]
    fig, ax = plt.subplots(figsize=(10, 6))
    colors = ['#4472C4' if v < 15 else '#ED7D31' if v < 20 else '#70AD47' for v in roes]
    ax.barh(range(len(names)), roes, color=colors, height=0.6)
    ax.set_yticks(range(len(names)))
    ax.set_yticklabels(names, fontsize=10)
    ax.set_xlabel('净资产收益率ROE（%）', fontsize=11)
    ax.set_title('2024年度主要中药上市公司ROE排名', fontsize=13, fontweight='bold')
    ax.invert_yaxis()
    ax.axvline(x=15, color='gray', linestyle='--', alpha=0.5)
    plt.tight_layout()
    plt.savefig(f'{chart_dir}/fig_roe_ranking_2024.png', dpi=150, bbox_inches='tight')
    plt.close()
    print('Chart 3 done')

    # ========== 图4: 华润三九现金流量结构 ==========
    r = []
    if cr_code:
        r = db.execute(text(
            "SELECT report_period, operating_cf_net_amount, investing_cf_net_amount, financing_cf_net_amount "
            "FROM cash_flow_sheet "
            "WHERE stock_code = :code AND report_period REGEXP '^[0-9]{4}FY$' "
            "ORDER BY report_period"
        ), {"code": cr_code}).fetchall()
    periods = [row[0] for row in r]
    op = [_to_wan(row[1]) or 0 for row in r]
    inv = [_to_wan(row[2]) or 0 for row in r]
    fin = [_to_wan(row[3]) or 0 for row in r]
    fig, ax = plt.subplots(figsize=(8, 5))
    x = range(len(periods))
    w = 0.25
    ax.bar([i-w for i in x], op, width=w, label='经营活动', color='#4472C4')
    ax.bar(x, inv, width=w, label='投资活动', color='#ED7D31')
    ax.bar([i+w for i in x], fin, width=w, label='筹资活动', color='#70AD47')
    ax.set_xticks(x)
    ax.set_xticklabels(periods, fontsize=10)
    ax.set_ylabel('金额（万元）', fontsize=10)
    ax.set_title('华润三九年度现金流量结构', fontsize=13, fontweight='bold')
    ax.legend()
    ax.axhline(y=0, color='black', linewidth=0.5)
    plt.tight_layout()
    plt.savefig(f'{chart_dir}/fig_cr999_cashflow.png', dpi=150, bbox_inches='tight')
    plt.close()
    print('Chart 4 done')

    # ========== 图5: 报告期数据分布 ==========
    r = db.execute(text(
        "SELECT report_period, COUNT(*) as cnt FROM core_performance_indicators_sheet "
        "GROUP BY report_period ORDER BY report_period"
    )).fetchall()
    periods = [row[0] for row in r]
    counts = [row[1] for row in r]
    fig, ax = plt.subplots(figsize=(10, 5))
    ax.bar(range(len(periods)), counts, color='#4472C4')
    ax.set_xticks(range(len(periods)))
    ax.set_xticklabels(periods, fontsize=9, rotation=45, ha='right')
    ax.set_ylabel('记录数', fontsize=11)
    ax.set_title('数据库各报告期记录分布', fontsize=13, fontweight='bold')
    for i, v in enumerate(counts):
        ax.text(i, v+1, str(v), ha='center', fontsize=8)
    plt.tight_layout()
    plt.savefig(f'{chart_dir}/fig_period_distribution.png', dpi=150, bbox_inches='tight')
    plt.close()
    print('Chart 5 done')

    # ========== 图6: 华润三九毛利率与ROE季度趋势 ==========
    r = []
    if cr_code:
        r = db.execute(text(
            "SELECT report_period, gross_profit_margin, roe "
            "FROM core_performance_indicators_sheet "
            "WHERE stock_code = :code "
            "ORDER BY report_year, report_period"
        ), {"code": cr_code}).fetchall()
    periods = [row[0] for row in r]
    gpm = [float(row[1]) if row[1] else None for row in r]
    roe = [float(row[2]) if row[2] else None for row in r]
    fig, ax = plt.subplots(figsize=(10, 5))
    x = range(len(periods))
    # Filter None values
    gpm_x = [i for i, v in enumerate(gpm) if v is not None]
    gpm_y = [v for v in gpm if v is not None]
    roe_x = list(x)
    roe_y = [v if v is not None else 0 for v in roe]
    ax.plot(gpm_x, gpm_y, 'o-', color='#4472C4', linewidth=2, label='毛利率(%)')
    ax.plot(roe_x, roe_y, 's-', color='#ED7D31', linewidth=2, label='ROE(%)')
    ax.set_xticks(x)
    ax.set_xticklabels(periods, fontsize=9, rotation=45, ha='right')
    ax.set_ylabel('百分比（%）', fontsize=10)
    ax.set_title('华润三九毛利率与ROE变化趋势', fontsize=13, fontweight='bold')
    ax.legend()
    ax.grid(True, alpha=0.3)
    plt.tight_layout()
    plt.savefig(f'{chart_dir}/fig_cr999_margin_roe.png', dpi=150, bbox_inches='tight')
    plt.close()
    print('Chart 6 done')

    # ========== 图7: 华润三九费用结构饼图 ==========
    r = []
    if cr_code:
        r = db.execute(text(
            "SELECT operating_expense_selling_expenses, operating_expense_administrative_expenses, "
            "operating_expense_rnd_expenses, operating_expense_financial_expenses "
            "FROM income_sheet WHERE report_period = '2024FY' AND stock_code = :code"
        ), {"code": cr_code}).fetchall()
    if r and any((v is not None) for v in r[0]):
        labels = ['销售费用', '管理费用', '研发费用', '财务费用']
        vals = [abs(float(r[0][i] or 0)) for i in range(4)]
        colors = ['#4472C4', '#ED7D31', '#70AD47', '#FFC000']
        fig, ax = plt.subplots(figsize=(7, 5))
        ax.pie(vals, labels=labels, colors=colors, autopct='%1.1f%%', startangle=90, textprops={'fontsize':11})
        ax.set_title('华润三九2024年度费用结构', fontsize=13, fontweight='bold')
        plt.tight_layout()
        plt.savefig(f'{chart_dir}/fig_cr999_expense_pie.png', dpi=150, bbox_inches='tight')
        plt.close()
    print('Chart 7 done')

    # ========== 图8: 跨表校验结果统计 ==========
    r = db.execute(text(
        "SELECT c.stock_abbr, c.asset_total_assets, "
        "b.liability_total_liabilities, b.equity_total_owners_equity "
        "FROM core_performance_indicators_sheet c "
        "JOIN balance_sheet b ON c.stock_code = b.stock_code AND c.report_period = b.report_period "
        "WHERE c.report_period = '2024FY' AND c.asset_total_assets IS NOT NULL "
        "AND b.liability_total_liabilities IS NOT NULL AND b.equity_total_owners_equity IS NOT NULL"
    )).fetchall()
    pass_c = warn_c = fail_c = 0
    for row in r:
        assets = float(row[1] or 0)
        calc = float(row[2] or 0) + float(row[3] or 0)
        if assets == 0: continue
        pct = abs(assets - calc) / assets * 100
        if pct <= 1: pass_c += 1
        elif pct <= 5: warn_c += 1
        else: fail_c += 1
    fig, ax = plt.subplots(figsize=(6, 5))
    labels = ['PASS(<=1%)', 'WARNING(1-5%)', 'FAIL(>5%)']
    vals = [pass_c, warn_c, fail_c]
    colors = ['#70AD47', '#FFC000', '#FF4444']
    ax.bar(labels, vals, color=colors, width=0.5)
    for i, v in enumerate(vals):
        ax.text(i, v+0.3, str(v), ha='center', fontsize=12, fontweight='bold')
    ax.set_ylabel('公司数量', fontsize=11)
    ax.set_title('2024FY资产负债恒等式校验结果', fontsize=13, fontweight='bold')
    plt.tight_layout()
    plt.savefig(f'{chart_dir}/fig_validation_result.png', dpi=150, bbox_inches='tight')
    plt.close()
    print('Chart 8 done')

    # ========== 图9: 核心业绩表字段完整度分布 ==========
    r = db.execute(text("SELECT stock_abbr, report_period FROM core_performance_indicators_sheet")).fetchall()
    completeness = []
    for row in r:
        r2 = db.execute(text(
            "SELECT (CASE WHEN total_operating_revenue IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN net_profit_10k_yuan IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN eps IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN roe IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN gross_profit_margin IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN net_profit_margin IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN asset_total_assets IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN equity_total_owners_equity IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN operating_cf_net_amount IS NOT NULL THEN 1 ELSE 0 END + "
            "CASE WHEN operating_revenue_yoy_growth IS NOT NULL THEN 1 ELSE 0 END) as filled "
            "FROM core_performance_indicators_sheet "
            "WHERE stock_abbr = :a AND report_period = :p"
        ), {'a': row[0], 'p': row[1]}).fetchone()
        if r2:
            completeness.append(r2[0] / 10 * 100)
    fig, ax = plt.subplots(figsize=(8, 5))
    bins = [0, 30, 50, 70, 80, 90, 100]
    ax.hist(completeness, bins=bins, color='#4472C4', edgecolor='white')
    ax.set_xlabel('字段完整度（%）', fontsize=11)
    ax.set_ylabel('记录数', fontsize=11)
    ax.set_title('核心业绩表字段完整度分布', fontsize=13, fontweight='bold')
    ax.axvline(x=50, color='red', linestyle='--', alpha=0.7, label='LLM补全阈值(50%)')
    ax.legend()
    plt.tight_layout()
    plt.savefig(f'{chart_dir}/fig_completeness_dist.png', dpi=150, bbox_inches='tight')
    plt.close()
    print('Chart 9 done')

    # ========== 图10: 各公司数据量热力图样式 ==========
    r = db.execute(text(
        "SELECT stock_abbr, report_period, COUNT(*) as cnt "
        "FROM core_performance_indicators_sheet "
        "GROUP BY stock_abbr, report_period "
        "ORDER BY stock_abbr, report_period"
    )).fetchall()
    # Build pivot data
    from collections import defaultdict
    pivot = defaultdict(dict)
    all_periods = sorted(set(row[1] for row in r))
    all_companies = sorted(set(row[0] for row in r))
    for row in r:
        pivot[row[0]][row[1]] = row[2]

    import numpy as np
    data = np.zeros((len(all_companies), len(all_periods)))
    for i, co in enumerate(all_companies):
        for j, p in enumerate(all_periods):
            data[i][j] = pivot[co].get(p, 0)

    fig, ax = plt.subplots(figsize=(12, 16))
    im = ax.imshow(data, cmap='Blues', aspect='auto')
    ax.set_xticks(range(len(all_periods)))
    ax.set_xticklabels(all_periods, fontsize=8, rotation=45, ha='right')
    ax.set_yticks(range(len(all_companies)))
    ax.set_yticklabels(all_companies, fontsize=7)
    ax.set_title('各公司各报告期数据填充情况', fontsize=13, fontweight='bold')
    plt.colorbar(im, ax=ax, label='记录数')
    plt.tight_layout()
    plt.savefig(f'{chart_dir}/fig_data_heatmap.png', dpi=150, bbox_inches='tight')
    plt.close()
    print('Chart 10 done')

print(f'\nAll charts saved to: {chart_dir}')
for f in sorted(os.listdir(chart_dir)):
    print(f'  {f} ({os.path.getsize(os.path.join(chart_dir, f))/1024:.0f} KB)')
