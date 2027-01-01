# -*- coding: utf-8 -*-
"""539002 建信新兴市场混合(QDII)A：持仓到公共行情缓存代理的映射。"""
PROXY_MAP = {
    "TSM": "US:TSM", "NVDA": "US:NVDA", "SNDK": "US:SNDK", "LITE": "US:LITE",
    "MU": "US:MU", "WDC": "US:WDC", "ASML": "US:ASML",
    "ASX": "US:EWT", "3711": "US:EWT", "000660": "US:EWY", "005930": "US:EWY",
}
DEFAULT_PROXY = {"US": "US:SOXX", "KR": "US:EWY", "TW": "US:EWT", "HK": "US:FXI", "CN": "IDX:000300"}
RESIDUAL_PROXY = "US:EEM"
BENCH_PROXY = "US:EEM"

def benchmark_returns(df):
    """合同基准代理：MSCI EM 90% + 中债 5% + 现金 5%（EEM 作为 MSCI EM 代理，仅影子期使用）。"""
    return 0.90 * df["r_EEM"].fillna(0.0) + 0.05 * df["r_CBOND"].fillna(0.0)
