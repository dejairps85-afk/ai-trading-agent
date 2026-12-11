"""Explicit manifest for the supplied June 2023 B3 example archives."""
from .b3_context_archive import audit_context_archive

def audit_examples(equities_path,currency_path):
    win=audit_context_archive(equities_path,family="WIN",
        positions_member="Equities/OpenPosition/Equities_Indexes_OpenPositionFile_20230609_1.csv",
        settlements_member="Equities/SettlementPrice/Equities_Indexes_EOD_SettlementPriceFile_Futures_20230612_1.csv")
    wdo=audit_context_archive(currency_path,family="WDO",
        positions_member="Currency/OpenPosition/Currency_OpenPositionFile_20230609_1.csv",
        settlements_member="Currency/SettlementPrice/Currency_EOD_SettlementPriceFile_Futures_20230612_1.csv",
        options_member="Currency/ReferencePrice/Currency_ReferencePriceFile_20230612_3.csv")
    return dict(WIN=win,WDO=wdo,training_approved=False,mode="PAPER_ONLY")
