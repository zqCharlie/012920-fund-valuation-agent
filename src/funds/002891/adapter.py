# -*- coding: utf-8 -*-
"""002891 华夏移动互联混合(QDII)：持仓到公共行情缓存代理的映射。"""
PROXY_MAP = {
    "INTC": "US:INTC", "MU": "US:MU", "NVDA": "US:NVDA", "TSM": "US:TSM",
    "MRVL": "US:MRVL", "AMD": "US:AMD", "COHR": "US:COHR", "LITE": "US:LITE",
    "SNDK": "US:SNDK", "WDC": "US:WDC", "ASML": "US:ASML",
    "SKHY": "US:EWY", "ONTO": "US:SOXX", "STX": "US:SOXX", "285A": "US:SOXX",
    "STM": "US:SOXX",
}
DEFAULT_PROXY = {"US": "US:SOXX", "KR": "US:EWY", "TW": "US:EWT", "HK": "US:FXI", "CN": "IDX:000300"}
RESIDUAL_PROXY = "US:QQQ"
BENCH_PROXY = "US:QQQ"

def benchmark_returns(df):
    """合同基准代理：NDX 65% + 恒生科技 15% + 成长/科技代理 5% + 中债 10% + 现金 5%（影子期）。"""
    return 0.65 * df["r_NDX"].fillna(0.0) + 0.15 * df["r_HSTECH"].fillna(0.0) + 0.05 * df["r_CYB"].fillna(0.0) + 0.10 * df["r_CBOND"].fillna(0.0)
