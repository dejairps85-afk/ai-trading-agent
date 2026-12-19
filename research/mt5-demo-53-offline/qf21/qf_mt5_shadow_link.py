"""Only validate_pair from Git blob 8a4fab27131a1e9b76ef3247588d1dea2c3b1e3d."""
import re
_PAIR_PREFIX = {"WDO": ("WDO", "DOL"), "WIN": ("WIN", "IND")}
_SYMBOL_RE = re.compile(r"^(WIN|WDO|IND|DOL)([A-Z]\d{2})$")
def validate_pair(mini, full):
    """Par mini/cheio mesmo ativo e vencimento; retorna asset."""
    m, f = _SYMBOL_RE.fullmatch(mini or ""), _SYMBOL_RE.fullmatch(full or "")
    if not m or not f:
        raise ValueError("simbolo_invalido")
    for asset, (mini_prefix, full_prefix) in _PAIR_PREFIX.items():
        if m.group(1) == mini_prefix and f.group(1) == full_prefix:
            if m.group(2) != f.group(2):
                raise ValueError("vencimento_mini_cheio_divergente")
            return asset
    raise ValueError("par_mini_cheio_incompativel")
