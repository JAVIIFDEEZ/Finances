"""How each figure of the platform is computed: one bilingual note per figure (ADR-0057).

A figure without its method is an opinion. Every figure the platform computes (a Sharpe
ratio, a VaR, a PBO, the funding of a perpetual) has a note here that says what it is, how
it is computed and what it does not say, with its references and the decisions (ADRs)
behind it. The API serves the catalogue (``/api/v1/methodology``) and links each field of
its responses to its note; a test fails when a figure has none. The documentation publishes
it (``docs/guide/methodology.md``, regenerated with ``just methodology``).

Texts are ``(spanish, english)`` pairs kept with their note, as the modules of the master
keep theirs: a translation cannot be missing and a note is read in one place.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Final

from investinglab.analytics.validation import CALIBRATED, Component
from investinglab.reporting.i18n import Language, Translator
from investinglab.reporting.markdown import MarkdownBuilder, MarkdownReport

if TYPE_CHECKING:
    from collections.abc import Mapping

    from investinglab.analytics.validation import VerdictPolicy

__all__ = [
    "AREA_TITLES",
    "DECISIONS",
    "METHODOLOGY",
    "Area",
    "Bilingual",
    "MethodNote",
    "decision_path",
    "main",
    "render_methodology",
]

type Bilingual = tuple[str, str]
"""A text as ``(spanish, english)``."""


class Area(StrEnum):
    """Where a figure belongs, in the order the catalogue is read."""

    PERFORMANCE = "performance"
    RISK = "risk"
    SIGNIFICANCE = "significance"
    BACKTEST = "backtest"
    ROBUSTNESS = "robustness"
    PREDICTION = "prediction"
    SIMULATION = "simulation"
    PORTFOLIO = "portfolio"
    MARKET = "market"
    TECHNICAL = "technical"
    FUNDAMENTALS = "fundamentals"
    DATA = "data"


AREA_TITLES: Final[Mapping[Area, Bilingual]] = MappingProxyType(
    {
        Area.PERFORMANCE: ("Rentabilidad", "Performance"),
        Area.RISK: ("Riesgo", "Risk"),
        Area.SIGNIFICANCE: ("Significación", "Significance"),
        Area.BACKTEST: ("Backtest", "Backtest"),
        Area.ROBUSTNESS: ("Robustez", "Robustness"),
        Area.PREDICTION: ("Predicción", "Prediction"),
        Area.SIMULATION: ("Simulación", "Simulation"),
        Area.PORTFOLIO: ("Carteras", "Portfolios"),
        Area.MARKET: ("Mercado", "Market"),
        Area.TECHNICAL: ("Análisis técnico", "Technical analysis"),
        Area.FUNDAMENTALS: ("Fundamentales", "Fundamentals"),
        Area.DATA: ("Datos", "Data"),
    }
)
"""The name of each area in both languages."""


DECISIONS: Final[Mapping[int, str]] = MappingProxyType(
    {
        6: "0006-strict-input-validation",
        7: "0007-time-representation",
        8: "0008-alignment-without-artificial-fill",
        9: "0009-point-in-time-economic-series",
        13: "0013-risk-metrics-and-portfolio-engine",
        14: "0014-currency-conversion-and-risk-free-rate",
        15: "0015-data-quality-diagnostics",
        16: "0016-monte-carlo-engine",
        19: "0019-bounded-memory-and-incremental-cache",
        20: "0020-risk-free-rate-conventions",
        21: "0021-union-calendar-annualisation-and-portfolio-memo",
        23: "0023-portfolio-optimization",
        24: "0024-goal-based-planning",
        31: "0031-flow-holding-rates-and-universes",
        34: "0034-technical-indicators-in-numpy",
        35: "0035-causal-price-patterns",
        36: "0036-price-structure-with-confirmation-times",
        37: "0037-conventional-indicator-readings",
        38: "0038-signal-panel-and-timeframe-confluence",
        40: "0040-asset-card-with-pillars",
        41: "0041-binance-funding-from-public-dumps",
        44: "0044-order-book-depth-by-bands",
        49: "0049-backtest-engine",
        51: "0051-market-cost-profiles",
        52: "0052-significance-and-purged-validation",
        53: "0053-robustness-of-a-selection",
        54: "0054-robustness-verdict-and-bias-checks",
        55: "0055-strategy-robustness-suite",
        56: "0056-null-worlds",
        58: "0058-calibrated-verdict",
        59: "0059-genetic-strategy-search",
        60: "0060-laboratory-fitness-and-gate",
        62: "0062-copying-a-leader",
        63: "0063-retest-cascade",
        64: "0064-parameter-space-permutation",
        65: "0065-triple-barrier-labelling",
        66: "0066-meta-model-and-conviction-sizing",
        67: "0067-conformal-prediction-sets",
        68: "0068-out-of-sample-cluster-importance",
        69: "0069-direction-model-with-naive-baselines",
        70: "0070-prediction-record-and-live-drift",
        71: "0071-append-only-prediction-store",
        73: "0073-trade-tape-session-vwap-and-large-trades",
        74: "0074-incubation-forward-record",
        75: "0075-server-stamped-incubations",
        76: "0076-search-registry",
        77: "0077-nightly-reoptimisation",
        78: "0078-near-misses",
        79: "0079-strategy-book-and-portfolio",
        80: "0080-strategy-comparison",
        82: "0082-point-in-time-financial-statements",
        83: "0083-point-in-time-valuation",
        84: "0084-valuation-across-currencies",
        85: "0085-sec-edgar-as-first-reported",
        86: "0086-issuer-profile",
        87: "0087-strategy-registry",
        88: "0088-strategy-dossier",
        89: "0089-champion-portfolio",
        90: "0090-portfolio-incubation",
        91: "0091-hand-picked-portfolio",
        92: "0092-portfolio-family",
        93: "0093-live-prediction-scoring",
        94: "0094-backtest-against-holding",
        95: "0095-incubation-against-its-backtest",
        96: "0096-portfolio-against-its-backtest",
    }
)
"""The document of each decision a note cites, in ``docs/adr/`` (a test checks they exist)."""


def decision_path(number: int) -> str:
    """Where a decision is written, from the repository's root: ``docs/adr/0054-….md``.

    Raises:
        KeyError: If no note cites it.
    """
    return f"docs/adr/{DECISIONS[number]}.md"


@dataclass(frozen=True, slots=True)
class MethodNote:
    """How one figure (or a family of figures read together) is computed.

    Attributes:
        key: Identifier (``sharpe``), stable: the API and the web link to it.
        area: Where it belongs.
        title: Its name.
        definition: What it is and how to read it.
        method: How it is computed.
        limits: What it does not say.
        references: The literature it follows.
        adrs: Numbers of the architecture decisions behind it.
    """

    key: str
    area: Area
    title: Bilingual
    definition: Bilingual
    method: Bilingual
    limits: Bilingual
    references: tuple[str, ...] = ()
    adrs: tuple[int, ...] = ()

    def text(self, part: str, language: Language | str) -> str:
        """``title``, ``definition``, ``method`` or ``limits`` in ``language``."""
        pair: Bilingual = getattr(self, part)
        return pair[0] if Language(language) is Language.ES else pair[1]


# ── References ─────────────────────────────────────────────────────────────

_ACERBI = (
    "Acerbi, C. & Tasche, D. (2002). On the coherence of expected shortfall. "
    "Journal of Banking & Finance, 26(7)."
)
_BAILEY_PSR = (
    "Bailey, D. H. & López de Prado, M. (2012). The Sharpe ratio efficient frontier. "
    "Journal of Risk, 15(2)."
)
_SIDAK = (
    "Šidák, Z. (1967). Rectangular confidence regions for the means of multivariate normal "
    "distributions. Journal of the American Statistical Association, 62(318)."
)
_BAILEY_DSR = (
    "Bailey, D. H. & López de Prado, M. (2014). The deflated Sharpe ratio: correcting for "
    "selection bias, backtest overfitting and non-normality. Journal of Portfolio "
    "Management, 40(5)."
)
_BAILEY_PBO = (
    "Bailey, D. H., Borwein, J., López de Prado, M. & Zhu, Q. J. (2017). The probability of "
    "backtest overfitting. Journal of Computational Finance, 20(4)."
)
_BAILEY_AMS = (
    "Bailey, D. H., Borwein, J., López de Prado, M. & Zhu, Q. J. (2014). Pseudo-mathematics "
    "and financial charlatanism. Notices of the AMS, 61(5)."
)
_BENJAMINI = (
    "Benjamini, Y. & Hochberg, Y. (1995). Controlling the false discovery rate. Journal of the "
    "Royal Statistical Society B, 57(1)."
)
_BLACK = (
    "Black, F. & Litterman, R. (1992). Global portfolio optimization. Financial Analysts "
    "Journal, 48(5)."
)
_CHERNOZHUKOV = (
    "Chernozhukov, V., Fernández-Val, I. & Galichon, A. (2010). Quantile and probability "
    "curves without crossing. Econometrica, 78(3)."
)
_CHOUEIFATY = (
    "Choueifaty, Y. & Coignard, Y. (2008). Toward maximum diversification. The Journal of "
    "Portfolio Management, 35(1)."
)
_CORNISH = (
    "Cornish, E. A. & Fisher, R. A. (1938). Moments and cumulants in the specification of "
    "distributions. Revue de l'Institut International de Statistique, 5(4)."
)
_DIEBOLD = (
    "Diebold, F. X. & Mariano, R. S. (1995). Comparing predictive accuracy. Journal of "
    "Business & Economic Statistics, 13(3)."
)
_HARVEY = (
    "Harvey, D., Leybourne, S. & Newbold, P. (1997). Testing the equality of prediction mean "
    "squared errors. International Journal of Forecasting, 13(2)."
)
_BRIER = (
    "Brier, G. W. (1950). Verification of forecasts expressed in terms of probability. "
    "Monthly Weather Review, 78(1)."
)
_GNEITING = (
    "Gneiting, T. & Raftery, A. E. (2007). Strictly proper scoring rules, prediction, and "
    "estimation. Journal of the American Statistical Association, 102(477)."
)
_DAMODARAN = (
    "Damodaran, A. (2012). Investment Valuation: Tools and Techniques for Determining the "
    "Value of Any Asset (3rd ed.). Wiley."
)
_DEB = (
    "Deb, K., Pratap, A., Agarwal, S. & Meyarivan, T. (2002). A fast and elitist multiobjective "
    "genetic algorithm: NSGA-II. IEEE Transactions on Evolutionary Computation, 6(2)."
)
_DIETTERICH = (
    "Dietterich, T. G. (1998). Approximate statistical tests for comparing supervised "
    "classification learning algorithms. Neural Computation, 10(7)."
)
_GIBBS = (
    "Gibbs, I. & Candès, E. (2021). Adaptive conformal inference under distribution shift. "
    "Advances in Neural Information Processing Systems, 34."
)
_ANGELOPOULOS = (
    "Angelopoulos, A. N. & Bates, S. (2021). A gentle introduction to conformal prediction and "
    "distribution-free uncertainty quantification. arXiv:2107.07511."
)
_GLASSERMAN = "Glasserman, P. (2003). Monte Carlo Methods in Financial Engineering. Springer."
_HOLM = (
    "Holm, S. (1979). A simple sequentially rejective multiple test procedure. Scandinavian "
    "Journal of Statistics, 6(2)."
)
_JOBSON = (
    "Jobson, J. D. & Korkie, B. M. (1981). Performance hypothesis testing with the Sharpe and "
    "Treynor measures. Journal of Finance, 36(4)."
)
_LEDOIT = (
    "Ledoit, O. & Wolf, M. (2004). A well-conditioned estimator for large-dimensional "
    "covariance matrices. Journal of Multivariate Analysis, 88(2)."
)
_LEDOIT_SHARPE = (
    "Ledoit, O. & Wolf, M. (2008). Robust performance hypothesis testing with the Sharpe "
    "ratio. Journal of Empirical Finance, 15(5)."
)
_LO = "Lo, A. W. (2002). The statistics of Sharpe ratios. Financial Analysts Journal, 58(4)."
_LOPEZ_AFML = "López de Prado, M. (2018). Advances in Financial Machine Learning. Wiley."
_LOPEZ_MLAM = "López de Prado, M. (2020). Machine Learning for Asset Managers. Cambridge."
_LOPEZ_HRP = (
    "López de Prado, M. (2016). Building diversified portfolios that outperform out of "
    "sample. Journal of Portfolio Management, 42(4)."
)
_MAILLARD = (
    "Maillard, S., Roncalli, T. & Teïletche, J. (2010). The properties of equally weighted "
    "risk contribution portfolios. Journal of Portfolio Management, 36(4)."
)
_MARKOWITZ = "Markowitz, H. (1952). Portfolio selection. Journal of Finance, 7(1)."
_MASTERS = "Masters, T. (2018). Testing and Tuning Market Trading Systems. Apress."
_MCNEMAR = (
    "McNemar, Q. (1947). Note on the sampling error of the difference between correlated "
    "proportions or percentages. Psychometrika, 12(2)."
)
_MEMMEL = (
    "Memmel, C. (2003). Performance hypothesis testing with the Sharpe ratio. Finance "
    "Letters, 1(1)."
)
_MERTENS = (
    "Mertens, E. (2002). Comments on variance of the IID estimator in Lo (2002). "
    "University of Basel, working paper."
)
_MURPHY = "Murphy, J. J. (1999). Technical Analysis of the Financial Markets. NYIF."
_NEWEY = (
    "Newey, W. K. & West, K. D. (1994). Automatic lag selection in covariance matrix "
    "estimation. Review of Economic Studies, 61(4)."
)
_JENSEN = (
    "Jensen, M. C. (1968). The performance of mutual funds in the period 1945-1964. "
    "Journal of Finance, 23(2)."
)
_GRINOLD = (
    "Grinold, R. C. & Kahn, R. N. (2000). Active Portfolio Management (2nd ed.). McGraw-Hill."
)
_PARDO = "Pardo, R. (2008). The Evaluation and Optimization of Trading Strategies (2nd ed.). Wiley."
_PLATT = (
    "Platt, J. (1999). Probabilistic outputs for support vector machines and comparisons to "
    "regularized likelihood methods. Advances in Large Margin Classifiers. MIT Press."
)
_PENMAN = (
    "Penman, S. H. (2013). Financial Statement Analysis and Security Valuation (5th ed.). "
    "McGraw-Hill."
)
_POLITIS = (
    "Politis, D. N. & Romano, J. P. (1994). The stationary bootstrap. Journal of the "
    "American Statistical Association, 89(428)."
)
_ROMANO = (
    "Romano, J. P. & Wolf, M. (2005). Stepwise multiple testing as formalized data snooping. "
    "Econometrica, 73(4)."
)
_SHARPE = "Sharpe, W. F. (1994). The Sharpe ratio. Journal of Portfolio Management, 21(1)."
_SORTINO = (
    "Sortino, F. & Price, L. (1994). Performance measurement in a downside risk framework. "
    "Journal of Investing, 3(3)."
)
_WALTON = (
    "Walton, D. (2014). Know Your System! Turning Data Mining from Bias to Benefit through "
    "System Parameter Permutation. NAAIM."
)
_WHITE = "White, H. (2000). A reality check for data snooping. Econometrica, 68(5)."
_WILDER = "Wilder, J. W. (1978). New Concepts in Technical Trading Systems. Trend Research."
_WILSON = (
    "Wilson, E. B. (1927). Probable inference, the law of succession, and statistical "
    "inference. Journal of the American Statistical Association, 22(158)."
)
_YOUDEN = "Youden, W. J. (1950). Index for rating diagnostic tests. Cancer, 3(1)."
_YOUNG = "Young, T. W. (1991). Calmar ratio: a smoother tool. Futures, 20(1)."

# ── The verdict's figures, from its policy ─────────────────────────────────

_CONTROLS: Final[Mapping[Component, Bilingual]] = MappingProxyType(
    {
        Component.PBO: ("PBO {weight} (1 - PBO)", "PBO {weight} (1 - PBO)"),
        Component.DSR: ("Sharpe deflactado {weight}", "deflated Sharpe {weight}"),
        Component.WALK_FORWARD: (
            "walk-forward {weight} (su eficiencia, 0 si pierde fuera de muestra)",
            "walk-forward {weight} (its efficiency, 0 if it loses out of sample)",
        ),
        Component.BOOTSTRAP: (
            "bootstrap {weight} (la probabilidad de beneficio)",
            "bootstrap {weight} (the chance of profit)",
        ),
        Component.PERMUTATION: (
            "permutación {weight} (1 - p/{alpha})",
            "permutation {weight} (1 - p/{alpha})",
        ),
    }
)


def _score_texts(policy: VerdictPolicy) -> tuple[Bilingual, Bilingual]:
    """The definition and the method of the score, with the policy's own figures."""
    order = sorted(policy.weights, key=lambda c: (-policy.weights[c], list(Component).index(c)))
    texts: list[tuple[str, str]] = []
    for language in Language:
        tr, index = Translator(language), 0 if language is Language.ES else 1
        controls = ", ".join(
            _CONTROLS[c][index].format(
                weight=tr.percent(policy.weights[c], 0),
                alpha=tr.number(policy.permutation_alpha, 2),
            )
            for c in order
        )
        values = {
            "robust": tr.integer(policy.robust_from),
            "fragile": tr.integer(policy.fragile_from),
            "controls": controls,
            "pbo_low": tr.number(policy.pbo_not_robust, 1),
            "pbo_high": tr.number(policy.pbo_overfit, 1),
            "cap_low": tr.integer(policy.cap_not_robust),
            "cap_high": tr.integer(policy.cap_overfit),
            "unstable": tr.percent(1 - policy.unstable_factor, 0),
            "lookahead": tr.integer(policy.cap_lookahead),
            "zero": _UNSCORED[index] if 0 in policy.weights.values() else "",
        }
        texts.append((_SCORE[0][index].format(**values), _SCORE[1][index].format(**values)))
    (definition_es, method_es), (definition_en, method_en) = texts
    return (definition_es, definition_en), (method_es, method_en)


_UNSCORED: Final[Bilingual] = (
    ", y un control con peso 0 se mide y se publica, pero no puntúa",
    ", and a control weighted 0 is measured and published, but does not score",
)

_SCORE: Final[tuple[Bilingual, Bilingual]] = (
    (
        (
            "Una cifra de 0 a 100 que resume los controles de sobreajuste y de ventaja: "
            "robusta desde {robust}, frágil desde {fragile} y sobreajustada por debajo. Cada "
            "componente es la parte de un control, de 0 a 1, antes de los pesos."
        ),
        (
            "A figure from 0 to 100 that sums up the controls of overfitting and edge: robust "
            "from {robust}, fragile from {fragile} and overfit below. Each component is a "
            "control's part, from 0 to 1, before the weights."
        ),
    ),
    (
        (
            "Media ponderada de los controles medidos, con los pesos calibrados: {controls}; lo "
            "no medido no pesa{zero}. Un PBO por encima de {pbo_low} la deja en {cap_low} como "
            "mucho y por encima de {pbo_high} en {cap_high}; la inestabilidad recursiva le "
            "quita un {unstable}; una fuga de información futura la deja en {lookahead}."
        ),
        (
            "Weighted mean of the controls measured, with the calibrated weights: {controls}; "
            "what was not measured does not weigh{zero}. A PBO above {pbo_low} caps it at "
            "{cap_low} and above {pbo_high} at {cap_high}; recursive instability takes "
            "{unstable} off; a look-ahead caps it at {lookahead}."
        ),
    ),
)

_SCORE_DEFINITION, _SCORE_METHOD = _score_texts(CALIBRATED)

# ── The notes ──────────────────────────────────────────────────────────────

_NOTES: Final[tuple[MethodNote, ...]] = (
    # ── Performance ──
    MethodNote(
        key="returns",
        area=Area.PERFORMANCE,
        title=("Retornos por periodo", "Returns per period"),
        definition=(
            (
                "El cambio relativo del precio entre dos observaciones consecutivas: la base "
                "de casi todas las demás cifras. Se resumen en su media, el mejor y el peor "
                "periodo, la proporción de periodos positivos y su histograma."
            ),
            (
                "The relative change of the price between two consecutive observations: the "
                "basis of almost every other figure. They are summarised by their mean, the "
                "best and the worst period, the share of positive periods and their histogram."
            ),
        ),
        method=(
            (
                "Retorno simple p_t / p_(t-1) - 1 en el calendario de cada activo, sobre el "
                "cierre ajustado cuando la fuente lo da (dividendos y splits). Un festivo es un "
                "hueco: el movimiento que lo atraviesa va a la siguiente sesión observada; "
                "nunca se inventa un retorno del 0\u00a0% ni se interpola."
            ),
            (
                "Simple return p_t / p_(t-1) - 1 on each asset's own calendar, on the adjusted "
                "close when the source gives it (dividends and splits). A holiday is a gap: the "
                "move across it goes to the next observed session; a 0% return is never made "
                "up and nothing is interpolated."
            ),
        ),
        limits=(
            (
                "La media aritmética no es lo que da componer: con volatilidad, la rentabilidad "
                "compuesta es menor. Un dato erróneo de la fuente se señala en la calidad de "
                "los datos, no se corrige."
            ),
            (
                "The arithmetic mean is not what compounding earns: with volatility, the "
                "compound return is lower. A wrong value from the source is flagged in the "
                "data quality, not corrected."
            ),
        ),
        adrs=(6, 8),
    ),
    MethodNote(
        key="total_return",
        area=Area.PERFORMANCE,
        title=("Rentabilidad total", "Total return"),
        definition=(
            (
                "Cuánto creció (o perdió) una inversión entre la primera y la última "
                "observación, sin anualizar."
            ),
            (
                "How much an investment grew (or lost) between the first and the last "
                "observation, not annualised."
            ),
        ),
        method=(
            (
                "El último precio entre el primero, menos uno (p_T / p_0 - 1), sobre el cierre "
                "ajustado cuando existe, así que incluye los dividendos reinvertidos. En una "
                "cartera, sobre su valor con su política de rebalanceo; en un backtest, sobre "
                "su capital."
            ),
            (
                "The last price over the first, minus one (p_T / p_0 - 1), on the adjusted "
                "close when there is one, so it includes reinvested dividends. For a "
                "portfolio, on its value under its rebalancing policy; for a backtest, on its "
                "equity."
            ),
        ),
        limits=(
            (
                "No dice cuánto tiempo hizo falta ni cuánto se sufrió por el camino: léela con "
                "la rentabilidad anualizada y la máxima caída."
            ),
            (
                "It says neither how long it took nor how much it hurt on the way: read it "
                "with the annualised return and the maximum drawdown."
            ),
        ),
    ),
    MethodNote(
        key="annualisation",
        area=Area.PERFORMANCE,
        title=("Anualización", "Annualisation"),
        definition=(
            (
                "Cuántos periodos tiene un año en el mercado y la frecuencia de la serie: el "
                "factor con que la rentabilidad, la volatilidad y los ratios pasan a base anual."
            ),
            (
                "How many periods a year has on the series' market and frequency: the factor "
                "that turns returns, volatility and ratios into yearly figures."
            ),
        ),
        method=(
            (
                "Se cuenta en el calendario del mercado: unas 252 sesiones al año en una bolsa, "
                "365 días en cripto, que no cierra, y sus múltiplos dentro del día. Una cartera "
                "de varios mercados usa la densidad observada en el calendario unión de sus "
                "sesiones; un funding que se paga cada 8 horas, 1095 periodos."
            ),
            (
                "Counted on the market's calendar: about 252 sessions a year on a stock "
                "exchange, 365 days in crypto, which never closes, and their multiples "
                "intraday. A portfolio across markets uses the density observed on the union "
                "calendar of their sessions; a funding paid every 8 hours, 1095 periods."
            ),
        ),
        limits=(
            (
                "La regla de la raíz del tiempo para la volatilidad supone retornos "
                "independientes: con autocorrelación, la volatilidad anual real es otra."
            ),
            (
                "The square-root-of-time rule for volatility assumes independent returns: with "
                "autocorrelation, the true yearly volatility is another."
            ),
        ),
        adrs=(7, 21),
    ),
    MethodNote(
        key="annualized_return",
        area=Area.PERFORMANCE,
        title=("Rentabilidad anualizada", "Annualised return"),
        definition=(
            (
                "La tasa anual constante que, compuesta, da la rentabilidad total en el mismo "
                "tiempo (la CAGR)."
            ),
            (
                "The constant yearly rate that, compounded, gives the total return over the "
                "same time (the CAGR)."
            ),
        ),
        method=(
            (
                "(1 + R)^(1/años) - 1, con años = periodos / periodos por año. Es geométrica: "
                "no es la media de los retornos por el número de periodos."
            ),
            (
                "(1 + R)^(1/years) - 1, with years = periods / periods per year. It is "
                "geometric: not the mean return times the number of periods."
            ),
        ),
        limits=(
            (
                "Sobre una ventana corta extrapola: unas semanas buenas dan cifras anuales "
                "enormes. No está definida tras perderlo todo."
            ),
            (
                "On a short window it extrapolates: a few good weeks give huge yearly figures. "
                "It is undefined after a total loss."
            ),
        ),
    ),
    MethodNote(
        key="volatility",
        area=Area.PERFORMANCE,
        title=("Volatilidad", "Volatility"),
        definition=(
            (
                "Cuánto se dispersan los retornos alrededor de su media: la medida de riesgo "
                "más usada. Se da por periodo y anualizada."
            ),
            (
                "How widely the returns spread around their mean: the most common measure of "
                "risk. Given per period and annualised."
            ),
        ),
        method=(
            (
                "Desviación típica muestral de los retornos simples (con n - 1), por la raíz de "
                "los periodos por año para anualizarla."
            ),
            (
                "Sample standard deviation of the simple returns (with n - 1), times the "
                "square root of the periods per year to annualise it."
            ),
        ),
        limits=(
            (
                "Trata igual las subidas que las caídas y no ve las colas: dos series con la "
                "misma volatilidad pueden caer de forma muy distinta (mira la asimetría, la "
                "curtosis y el VaR)."
            ),
            (
                "It treats rises and falls alike and does not see the tails: two series with "
                "the same volatility can fall very differently (see the skewness, the kurtosis "
                "and the VaR)."
            ),
        ),
    ),
    MethodNote(
        key="moments",
        area=Area.PERFORMANCE,
        title=("Asimetría y curtosis", "Skewness and kurtosis"),
        definition=(
            (
                "La forma de la distribución de los retornos. Una asimetría negativa dice que "
                "las caídas grandes son más frecuentes que las subidas grandes; una curtosis "
                "en exceso positiva, que hay más extremos que en una normal (colas gruesas)."
            ),
            (
                "The shape of the distribution of the returns. A negative skewness says that "
                "large falls are more frequent than large rises; a positive excess kurtosis, "
                "that there are more extremes than in a normal one (fat tails)."
            ),
        ),
        method=(
            (
                "Momentos muestrales corregidos por sesgo (Fisher-Pearson ajustado, los de "
                "Excel y pandas). La curtosis se da en exceso sobre la normal: 0 en una normal."
            ),
            (
                "Bias-corrected sample moments (adjusted Fisher-Pearson, Excel's and pandas'). "
                "The kurtosis is given in excess of the normal: 0 for a normal distribution."
            ),
        ),
        limits=(
            (
                "Muy sensibles a unos pocos extremos; necesitan muchas observaciones para "
                "estabilizarse."
            ),
            "Very sensitive to a few extremes; they need many observations to settle.",
        ),
    ),
    # ── Risk ──
    MethodNote(
        key="drawdown",
        area=Area.RISK,
        title=("Caída desde máximos", "Drawdown"),
        definition=(
            (
                "Cuánto está el valor por debajo del máximo alcanzado hasta ese momento. La "
                "máxima caída es la peor de la serie; un episodio va de un máximo hasta que se "
                "recupera."
            ),
            (
                "How far the value stands below the highest it had reached so far. The maximum "
                "drawdown is the worst of the series; an episode runs from a peak until it is "
                "recovered."
            ),
        ),
        method=(
            (
                "p_t / max(p_0, ..., p_t) - 1, entre -100\u00a0% y 0; los precios no "
                "observados se saltan. La duración de un episodio se cuenta en periodos."
            ),
            (
                "p_t / max(p_0, ..., p_t) - 1, from -100% to 0; unobserved prices are skipped. "
                "An episode's duration is counted in periods."
            ),
        ),
        limits=(
            (
                "Depende de la ventana: una serie más larga solo puede tener una máxima caída "
                "igual o peor. Con datos diarios no se ven las caídas dentro del día."
            ),
            (
                "It depends on the window: a longer series can only have an equal or worse "
                "maximum drawdown. Daily data cannot see the falls within a day."
            ),
        ),
    ),
    MethodNote(
        key="sharpe",
        area=Area.RISK,
        title=("Ratio de Sharpe", "Sharpe ratio"),
        definition=(
            (
                "Rentabilidad por unidad de riesgo: cuánto exceso sobre el tipo libre de riesgo "
                "se obtuvo por cada unidad de volatilidad, en base anual."
            ),
            (
                "Return per unit of risk: how much excess over the risk-free rate was earned "
                "for each unit of volatility, on a yearly basis."
            ),
        ),
        method=(
            (
                "La media de los retornos en exceso del tipo libre de riesgo de cada periodo, "
                "entre su desviación típica (con n - 1), por la raíz de los periodos por año. "
                "Sin definir con menos de dos retornos o con retornos constantes."
            ),
            (
                "The mean of the returns in excess of each period's risk-free rate, over their "
                "standard deviation (with n - 1), times the square root of the periods per "
                "year. Undefined with fewer than two returns or constant ones."
            ),
        ),
        limits=(
            (
                "Es una estimación con error (mira su intervalo y el PSR) y castiga igual la "
                "volatilidad al alza que a la baja. Elegido entre muchas pruebas sale inflado: "
                "mira el Sharpe deflactado."
            ),
            (
                "It is an estimate with an error (see its interval and the PSR) and penalises "
                "upside volatility as much as downside. Chosen among many trials it comes out "
                "inflated: see the deflated Sharpe ratio."
            ),
        ),
        references=(_SHARPE,),
        adrs=(13,),
    ),
    MethodNote(
        key="sharpe_standard_error",
        area=Area.RISK,
        title=("Error estándar del Sharpe", "Sharpe ratio standard error"),
        definition=(
            (
                "La incertidumbre del Sharpe estimado: cuánto podría variar con otra muestra "
                "de la misma estrategia."
            ),
            (
                "The uncertainty of the estimated Sharpe ratio: how much it could vary with "
                "another sample of the same strategy."
            ),
        ),
        method=(
            (
                "Mertens (2002), que extiende Lo (2002) a retornos asimétricos y de colas "
                "gruesas: Var(SR) = (1 + SR^2/2 - asimetría·SR + curtosis en exceso/4·SR^2) / n "
                "para el Sharpe por periodo SR; se anualiza al final."
            ),
            (
                "Mertens (2002), which extends Lo (2002) to skewed and fat-tailed returns: "
                "Var(SR) = (1 + SR^2/2 - skewness·SR + excess kurtosis/4·SR^2) / n for the "
                "per-period Sharpe ratio SR; it is annualised at the end."
            ),
        ),
        limits=(
            "Supone retornos independientes: con autocorrelación se queda corto.",
            "It assumes independent returns: with autocorrelation it falls short.",
        ),
        references=(_LO, _MERTENS),
        adrs=(13,),
    ),
    MethodNote(
        key="sortino",
        area=Area.RISK,
        title=("Ratio de Sortino", "Sortino ratio"),
        definition=(
            (
                "Como el Sharpe, pero solo castiga la volatilidad de las caídas: el exceso de "
                "rentabilidad por unidad de riesgo a la baja."
            ),
            (
                "Like the Sharpe ratio, but it only penalises the volatility of the falls: the "
                "excess return per unit of downside risk."
            ),
        ),
        method=(
            (
                "La media de los retornos en exceso entre su desviación a la baja (la raíz de "
                "la media de los déficits bajo cero al cuadrado, con todos los periodos en el "
                "denominador), por la raíz de los periodos por año."
            ),
            (
                "The mean excess return over its downside deviation (the root mean square of "
                "the shortfalls below zero, with every period in the denominator), times the "
                "square root of the periods per year."
            ),
        ),
        limits=(
            ("Con pocas caídas en la muestra, el denominador es pequeño y el ratio, inestable."),
            "With few falls in the sample, the denominator is small and the ratio unstable.",
        ),
        references=(_SORTINO,),
        adrs=(13,),
    ),
    MethodNote(
        key="calmar",
        area=Area.RISK,
        title=("Ratio de Calmar", "Calmar ratio"),
        definition=(
            (
                "Rentabilidad anual por unidad de la peor caída: cuánto se ganó al año por "
                "cada punto de máxima caída."
            ),
            (
                "Yearly return per unit of the worst fall: how much was earned a year for each "
                "point of maximum drawdown."
            ),
        ),
        method=(
            (
                "La rentabilidad anualizada entre el valor absoluto de la máxima caída, sobre "
                "todo el periodo analizado (no los 36 meses de la definición original). Sin "
                "definir si nunca cayó."
            ),
            (
                "The annualised return over the absolute maximum drawdown, over the whole "
                "period analysed (not the 36 months of the original definition). Undefined if "
                "it never fell."
            ),
        ),
        limits=(
            (
                "Descansa en un único episodio, la peor caída, y mejora en ventanas cortas que "
                "no la contienen."
            ),
            (
                "It rests on a single episode, the worst fall, and improves on short windows "
                "that do not contain it."
            ),
        ),
        references=(_YOUNG,),
        adrs=(13,),
    ),
    MethodNote(
        key="risk_free",
        area=Area.RISK,
        title=("Tipo libre de riesgo", "Risk-free rate"),
        definition=(
            (
                "La rentabilidad sin riesgo que se resta para medir el exceso del Sharpe y el "
                "Sortino: su media anual efectiva y su cobertura, la proporción de periodos con "
                "un tipo conocido."
            ),
            (
                "The riskless return subtracted to measure the excess of the Sharpe and "
                "Sortino ratios: its average effective annual rate and its coverage, the share "
                "of periods with a known rate."
            ),
        ),
        method=(
            (
                "El tipo de la divisa de la serie conocido en cada fecha (el último publicado, "
                "sin mirar al futuro), convertido de su convención de cotización (ACT/360 en el "
                "mercado monetario) a TAE y de ahí al tipo de cada periodo."
            ),
            (
                "The rate of the series' currency known at each date (the latest published, "
                "never a later one), converted from its quoting convention (ACT/360 in money "
                "markets) to an effective annual rate and from it to each period's rate."
            ),
        ),
        limits=(
            (
                "Un periodo sin tipo publicado no se rellena: la cobertura lo dice. Es el tipo "
                "de la divisa, no el coste de financiación de cada inversor."
            ),
            (
                "A period without a published rate is not filled in: the coverage says so. It "
                "is the currency's rate, not each investor's cost of funding."
            ),
        ),
        adrs=(9, 14, 20),
    ),
    MethodNote(
        key="value_at_risk",
        area=Area.RISK,
        title=("VaR y CVaR", "VaR and CVaR"),
        definition=(
            (
                "El VaR al 95\u00a0% es la pérdida de un periodo que solo se supera el "
                "5\u00a0% de las veces; el CVaR (expected shortfall), la pérdida media en ese "
                "5\u00a0% peor. Se dan como pérdidas positivas."
            ),
            (
                "The 95% VaR is the loss over one period exceeded only 5% of the time; the "
                "CVaR (expected shortfall), the average loss in that worst 5%. Both are given "
                "as positive losses."
            ),
        ),
        method=(
            (
                "Tres métodos: histórico (el cuantil empírico de los retornos, sin suponer "
                "distribución), normal (con la media y la volatilidad muestrales) y "
                "Cornish-Fisher (el cuantil normal corregido por asimetría y curtosis, "
                "reordenado donde la expansión deja de ser monótona)."
            ),
            (
                "Three methods: historical (the empirical quantile of the returns, with no "
                "distribution assumed), Gaussian (with the sample mean and volatility) and "
                "Cornish-Fisher (the normal quantile corrected for skewness and kurtosis, "
                "rearranged where the expansion stops being monotonic)."
            ),
        ),
        limits=(
            (
                "Mira al pasado: no anticipa una crisis que no esté en la muestra. Es por "
                "periodo, no sobre un horizonte, y el VaR no dice cuánto se pierde más allá "
                "del umbral (el CVaR sí)."
            ),
            (
                "It looks at the past: it cannot foresee a crisis that is not in the sample. "
                "It is per period, not over a horizon, and the VaR does not say how much is "
                "lost beyond its threshold (the CVaR does)."
            ),
        ),
        references=(_CORNISH, _ACERBI, _CHERNOZHUKOV),
        adrs=(13,),
    ),
    # ── Significance ──
    MethodNote(
        key="sharpe_interval",
        area=Area.SIGNIFICANCE,
        title=("Intervalo del Sharpe", "Sharpe ratio interval"),
        definition=(
            (
                "Dónde está el Sharpe verdadero con la confianza dada (95\u00a0%): si el "
                "intervalo contiene el cero, la muestra no distingue la estrategia de no tener "
                "ventaja."
            ),
            (
                "Where the true Sharpe ratio lies with the given confidence (95%): if the "
                "interval contains zero, the sample cannot tell the strategy from having no "
                "edge."
            ),
        ),
        method=(
            (
                "El Sharpe por periodo más y menos z veces su error estándar de Lo y Mertens "
                "con n - 1 (la forma de Bailey y López de Prado), construido por periodo y "
                "anualizado al final, sobre los retornos del backtest vela a vela."
            ),
            (
                "The per-period Sharpe ratio plus and minus z times its Lo and Mertens "
                "standard error with n - 1 (Bailey and López de Prado's form), built per "
                "period and annualised at the end, on the backtest's returns bar by bar."
            ),
        ),
        limits=(
            (
                "Supone retornos independientes y una sola prueba: no sabe cuántas estrategias "
                "se probaron antes de elegir esta (eso lo corrige el Sharpe deflactado)."
            ),
            (
                "It assumes independent returns and a single trial: it does not know how many "
                "strategies were tried before this one was chosen (the deflated Sharpe ratio "
                "corrects that)."
            ),
        ),
        references=(_LO, _MERTENS, _BAILEY_PSR),
        adrs=(52,),
    ),
    MethodNote(
        key="probabilistic_sharpe",
        area=Area.SIGNIFICANCE,
        title=("Sharpe probabilístico (PSR)", "Probabilistic Sharpe ratio (PSR)"),
        definition=(
            (
                "La probabilidad de que el Sharpe verdadero supere una referencia (cero: ¿hay "
                "ventaja?), dados la longitud de la muestra y la forma de sus retornos."
            ),
            (
                "The probability that the true Sharpe ratio beats a benchmark (zero: is there "
                "an edge?), given the length of the sample and the shape of its returns."
            ),
        ),
        method=(
            (
                "La normal acumulada de (SR - SR*)·raíz(n - 1) / raíz(1 - asimetría·SR + "
                "(curtosis - 1)/4·SR^2), con el Sharpe por periodo SR, la referencia SR* en la "
                "misma escala y la curtosis completa, no en exceso."
            ),
            (
                "The cumulative normal of (SR - SR*)·sqrt(n - 1) / sqrt(1 - skewness·SR + "
                "(kurtosis - 1)/4·SR^2), with the per-period Sharpe ratio SR, the benchmark SR* "
                "on the same scale and the full kurtosis, not the excess."
            ),
        ),
        limits=(
            (
                "No corrige la búsqueda: un PSR alto de la mejor de mil estrategias no prueba "
                "nada (el Sharpe deflactado sí la corrige)."
            ),
            (
                "It does not correct for the search: a high PSR for the best of a thousand "
                "strategies proves nothing (the deflated Sharpe ratio does correct for it)."
            ),
        ),
        references=(_BAILEY_PSR,),
        adrs=(52,),
    ),
    MethodNote(
        key="min_track_record",
        area=Area.SIGNIFICANCE,
        title=("Historial mínimo", "Minimum track record"),
        definition=(
            (
                "Cuántas observaciones harían falta para afirmar, con la confianza dada, que el "
                "Sharpe supera la referencia. Si son menos de las que hay, la afirmación ya se "
                "sostiene; ninguna basta si no la supera."
            ),
            (
                "How many observations it would take to claim, with the given confidence, "
                "that the Sharpe ratio beats the benchmark. Fewer than there are: the claim "
                "holds already; none is enough if it does not beat it."
            ),
        ),
        method=(
            (
                "1 + (1 - asimetría·SR + (curtosis - 1)/4·SR^2)·(z / (SR - SR*))^2, redondeado "
                "hacia arriba, con z el cuantil normal de la confianza."
            ),
            (
                "1 + (1 - skewness·SR + (kurtosis - 1)/4·SR^2)·(z / (SR - SR*))^2, rounded up, "
                "with z the normal quantile of the confidence."
            ),
        ),
        limits=(
            "Hereda los supuestos del PSR: retornos independientes y una sola prueba.",
            "It inherits the PSR's assumptions: independent returns and a single trial.",
        ),
        references=(_BAILEY_PSR,),
        adrs=(52,),
    ),
    MethodNote(
        key="sharpe_difference",
        area=Area.SIGNIFICANCE,
        title=("Diferencia de Sharpe entre dos estrategias", "Sharpe ratio difference"),
        definition=(
            (
                "Cuánto mayor es el Sharpe de una estrategia que el de otra sobre las mismas "
                "velas, con su intervalo y su p-valor. Si el intervalo contiene el cero, las "
                "velas no distinguen cuál de las dos es mejor, aunque una gane en el papel."
            ),
            (
                "How much higher one strategy's Sharpe ratio is than another's on the same "
                "bars, with its interval and p-value. If the interval contains zero, the bars "
                "cannot tell which of the two is better, even if one wins on paper."
            ),
        ),
        method=(
            (
                "La prueba pareada de Ledoit y Wolf: el método delta sobre los cuatro momentos "
                "de las dos series (sus medias y sus segundos momentos), con la covarianza de "
                "esos momentos estimada con el núcleo de Bartlett, el retardo de Newey y West, "
                "floor(4·(T/100)^(2/9)), y la corrección T/(T - 4) de muestra pequeña. Aprovecha "
                "lo que comparten las dos estrategias: dos que se mueven juntas se distinguen "
                "con menos velas que comparando sus dos intervalos por separado. Se anualiza "
                "como los Sharpe que se muestran, de modo que la diferencia es exactamente la "
                "resta de los dos."
            ),
            (
                "Ledoit and Wolf's paired test: the delta method on the two series' four "
                "moments (their means and second moments), with the moments' covariance "
                "estimated with the Bartlett kernel, Newey and West's lag, "
                "floor(4·(T/100)^(2/9)), and the small-sample correction T/(T - 4). It uses "
                "what the two strategies share: two that move together are told apart with "
                "fewer bars than by comparing their two intervals separately. It is annualised "
                "as the ratios shown, so the difference is exactly one less the other."
            ),
        ),
        limits=(
            (
                "Es asintótica: con pocas velas o colas muy gruesas el intervalo es optimista "
                "(Ledoit y Wolf proponen para eso un bootstrap por bloques). Cada intervalo es "
                "de su par solo: entre varias estrategias, la decisión la corrige Holm. No se "
                "mide con menos de 20 velas comunes, si una estrategia nunca se movió o si las "
                "dos se mueven como una sola."
            ),
            (
                "It is asymptotic: with few bars or very heavy tails the interval is "
                "optimistic (Ledoit and Wolf propose a block bootstrap for that). Each "
                "interval is of its pair alone: among several strategies, Holm corrects the "
                "decision. It is not measured with fewer than 20 shared bars, when a strategy "
                "never moved, or when the two move as one."
            ),
        ),
        references=(_LEDOIT_SHARPE, _JOBSON, _MEMMEL, _NEWEY),
        adrs=(80,),
    ),
    MethodNote(
        key="holm_correction",
        area=Area.SIGNIFICANCE,
        title=("Corrección de Holm", "Holm's correction"),
        definition=(
            (
                "El p-valor de cada par, corregido por todos los pares que se probaron a la "
                "vez. Al comparar cuatro estrategias se prueban seis pares: sin corregir, la "
                "probabilidad de declarar al menos una diferencia falsa pasa del 5\u00a0% a "
                "cerca del 26\u00a0%. Con la corrección, «A es mejor que B» es falso en algún "
                "par de la comparación como mucho con la probabilidad del nivel."
            ),
            (
                "Each pair's p-value, corrected for every pair tested together. Comparing four "
                "strategies tests six pairs: uncorrected, the probability of declaring at "
                "least one false difference rises from 5% to about 26%. With the correction, "
                "«A is better than B» is false for some pair of the comparison with at most "
                "the level's probability."
            ),
        ),
        method=(
            (
                "El procedimiento escalonado de Holm: ordenados de menor a mayor, el p-valor "
                "i-ésimo de m se multiplica por (m - i + 1), se toma el máximo acumulado y se "
                "limita a 1; un par es significativo si el suyo no pasa del nivel. Controla el "
                "error familiar en sentido fuerte sin suponer nada sobre cómo dependen los "
                "pares entre sí, y nunca descarta lo que conserva Bonferroni. Una estrategia "
                "lidera solo si supera a cada una de las demás con una diferencia que sobrevive "
                "a la corrección; si no, no hay líder."
            ),
            (
                "Holm's step-down procedure: sorted from smallest to largest, the i-th of m "
                "p-values is multiplied by (m - i + 1), its running maximum is taken and "
                "capped at 1; a pair is significant if its own does not exceed the level. It "
                "controls the familywise error in the strong sense with no assumption on how "
                "the pairs depend on each other, and never drops what Bonferroni keeps. A "
                "strategy leads only if it beats each of the others by a difference that "
                "survives the correction; otherwise there is no leader."
            ),
        ),
        limits=(
            (
                "Es conservadora cuando los pares se parecen mucho (una prueba que modela la "
                "dependencia, como la de Romano y Wolf, tiene más potencia). Corrige los pares "
                "de esta comparación, no las estrategias que se probaron antes para llegar a "
                "ellas: eso lo mide el Sharpe deflactado del Laboratorio."
            ),
            (
                "It is conservative when the pairs resemble each other (a test that models "
                "the dependence, like Romano and Wolf's, has more power). It corrects the "
                "pairs of this comparison, not the strategies tried before to reach them: the "
                "Laboratory's deflated Sharpe ratio measures that."
            ),
        ),
        references=(_HOLM, _ROMANO),
        adrs=(80,),
    ),
    # ── Backtest ──
    MethodNote(
        key="execution",
        area=Area.BACKTEST,
        title=("Ejecución de las órdenes", "Order execution"),
        definition=(
            (
                "A qué precio y con cuánto entra y sale cada operación del backtest, y cuántas "
                "velas dura."
            ),
            (
                "At what price and with how much each trade of the backtest enters and exits, "
                "and how many bars it lasts."
            ),
        ),
        method=(
            (
                "Una señal se calcula con el cierre de una vela y se ejecuta en la apertura de "
                "la siguiente sesión. Los stops y objetivos se ejecutan a su precio dentro de "
                "la vela que los toca (si toca ambos, el stop) y la salida por tiempo, en la "
                "apertura en que vence. Cada ejecución paga el deslizamiento: se compra más "
                "caro y se vende más barato. El tamaño sale del capital y de la regla de "
                "dimensionado."
            ),
            (
                "A signal is computed with a bar's close and executed at the next session's "
                "open. Stops and targets fill at their own price within the bar that touches "
                "them (the stop, if it touches both) and the exit by time at the open it falls "
                "due. Every fill pays the slippage: it buys dearer and sells cheaper. The size "
                "comes from the equity and the sizing rule."
            ),
        ),
        limits=(
            (
                "No modela el libro de órdenes: supone que cualquier tamaño se llena con el "
                "deslizamiento fijado, y que un stop se ejecuta a su precio aunque el mercado "
                "abra más allá."
            ),
            (
                "It does not model the order book: it assumes any size fills with the given "
                "slippage, and that a stop fills at its price even when the market opens "
                "beyond it."
            ),
        ),
        adrs=(49,),
    ),
    MethodNote(
        key="equity",
        area=Area.BACKTEST,
        title=("Capital y resultado", "Equity and result"),
        definition=(
            (
                "El valor de la cuenta del backtest al cierre de cada vela, el capital final, "
                "su rentabilidad total y el resultado de cada operación."
            ),
            (
                "The value of the backtest's account at each bar's close, the final equity, "
                "its total return and the result of each trade."
            ),
        ),
        method=(
            (
                "Efectivo más la posición valorada al cierre, neto de comisiones, impuestos, "
                "deslizamiento y carry. El resultado de una operación es su ganancia neta; su "
                "rentabilidad, esa ganancia sobre lo que comprometió. Un backtest con "
                "precios ajustados opera la rentabilidad total (dividendos reinvertidos)."
            ),
            (
                "Cash plus the position valued at the close, net of commissions, taxes, "
                "slippage and carry. A trade's result is its net gain; its return, that gain "
                "over what it committed. A backtest on adjusted prices trades the total return "
                "(dividends reinvested)."
            ),
        ),
        limits=(
            (
                "Es un solo camino por la historia: no dice qué habría pasado con otro orden "
                "de los mismos movimientos (para eso, el bootstrap y la permutación)."
            ),
            (
                "It is a single path through history: it does not say what another order of "
                "the same moves would have done (the bootstrap and the permutation do)."
            ),
        ),
        adrs=(49,),
    ),
    MethodNote(
        key="buy_and_hold",
        area=Area.BACKTEST,
        title=("Comprar y mantener", "Buy and hold"),
        definition=(
            (
                "La referencia de un backtest: lo que habría dado mantener el instrumento "
                "durante las mismas velas."
            ),
            (
                "A backtest's benchmark: what holding the instrument over the same bars would "
                "have earned."
            ),
        ),
        method=(
            (
                "El último cierre entre el primero, menos uno, sobre los mismos precios que el "
                "backtest (ajustados si la serie los tiene) y sin costes."
            ),
            (
                "The last close over the first, minus one, on the same prices as the backtest "
                "(adjusted if the series has them) and without costs."
            ),
        ),
        limits=(
            (
                "No tiene en cuenta el riesgo: una estrategia que gana menos con mucha menos "
                "caída puede ser mejor."
            ),
            (
                "It does not account for risk: a strategy that earns less with a much smaller "
                "drawdown can be better."
            ),
        ),
        adrs=(49,),
    ),
    MethodNote(
        key="backtest_relative",
        area=Area.BACKTEST,
        title=("Frente a mantener", "Against holding"),
        definition=(
            (
                "Cuánto del movimiento del instrumento lleva la estrategia: su beta frente a "
                "mantenerlo durante las mismas velas, la correlación de los dos rendimientos y "
                "la parte de su varianza que explica mantener (R²)."
            ),
            (
                "How much of the instrument's move the strategy carries: its beta against "
                "holding it over the same bars, the correlation of the two returns and the "
                "share of its variance that holding explains (R²)."
            ),
        ),
        method=(
            (
                "Regresión por mínimos cuadrados del rendimiento de cada vela de la "
                "estrategia sobre el de mantener, r = a + b·m + e, desde la segunda vela (la "
                "primera es de la que parten las dos). Mantener es el cierre de cada vela "
                "entre el primero, sobre los mismos precios que el backtest y sin costes. "
                "Hacen falta 20 velas; si mantener no se movió, no hay regresión. En una "
                "cartera incubada, mantener es comprar cada instrumento con su peso en la "
                "primera sesión compartida tras fijarla, sobre las sesiones que comparten."
            ),
            (
                "Least-squares regression of the strategy's return at each bar on holding's, "
                "r = a + b·m + e, from the second bar (the first is where both start). Holding "
                "is each bar's close over the first, on the same prices as the backtest and "
                "without costs. It needs 20 bars; if holding did not move, there is no "
                "regression. For an incubated portfolio, holding is buying each instrument "
                "with its weight on the first shared session after it was fixed, over the "
                "sessions they share."
            ),
        ),
        limits=(
            (
                "Una beta fija resume una relación que cambia: una estrategia que entra y "
                "sale tiene beta 1 dentro y 0 fuera, y la regresión da la media. La "
                "referencia es el propio instrumento, no un índice ni la renta fija."
            ),
            (
                "A fixed beta sums up a relation that changes: a strategy that goes in and out "
                "has beta 1 inside and 0 outside, and the regression gives the average. The "
                "benchmark is the instrument itself, not an index nor the risk-free rate."
            ),
        ),
        references=(_JENSEN,),
        adrs=(49, 94, 96),
    ),
    MethodNote(
        key="backtest_alpha",
        area=Area.BACKTEST,
        title=("Alfa frente a mantener", "Alpha against holding"),
        definition=(
            (
                "El rendimiento anual de la estrategia que no explica mantener el "
                "instrumento, y si va más allá del azar."
            ),
            (
                "The strategy's annual return that holding the instrument does not explain, "
                "and whether it is beyond chance."
            ),
        ),
        method=(
            (
                "El término independiente de la regresión frente a mantener, por vela, "
                "multiplicado por las velas de un año de su mercado. Su error es el de Newey "
                "y West (núcleo de Bartlett, retardo floor(4·(T/100)^(2/9))) con la "
                "corrección n/(n - 2): una estrategia que mantiene posiciones varias velas "
                "tiene residuos autocorrelacionados, y el error ordinario los contaría como "
                "independientes. La p es de dos colas, con la t de Student de n - 2 grados de "
                "libertad."
            ),
            (
                "The intercept of the regression on holding, per bar, multiplied by the bars "
                "in a year on its market. Its error is Newey and West's (Bartlett's kernel, "
                "lag floor(4·(T/100)^(2/9))) with the n/(n - 2) correction: a strategy that "
                "holds positions for several bars has autocorrelated residuals, and the "
                "ordinary error would count them as independent. The p-value is two-sided, "
                "with Student's t on n - 2 degrees of freedom."
            ),
        ),
        limits=(
            (
                "Es aritmética y antes de impuestos sobre las ganancias. Un backtest elegido "
                "entre muchos tiene un alfa sesgado al alza: su p no descuenta la búsqueda "
                "(para eso, el Laboratorio y su N). No es la alfa de un modelo de factores."
            ),
            (
                "It is arithmetic and before taxes on gains. A backtest chosen among many has "
                "an alpha biased upwards: its p-value does not discount the search (for that, "
                "the Laboratory and its N). It is not a factor model's alpha."
            ),
        ),
        references=(_JENSEN, _NEWEY),
        adrs=(94,),
    ),
    MethodNote(
        key="backtest_active",
        area=Area.BACKTEST,
        title=("Rendimiento activo", "Active return"),
        definition=(
            (
                "Lo que la estrategia se separa de mantener: la media anual de la diferencia "
                "de rendimientos, su desviación (tracking error) y el cociente de las dos "
                "(ratio de información)."
            ),
            (
                "How far the strategy departs from holding: the annual mean of the difference "
                "in returns, its deviation (tracking error) and the ratio of the two "
                "(information ratio)."
            ),
        ),
        method=(
            (
                "La diferencia de cada vela, r - m. Su media por las velas de un año; su "
                "desviación típica muestral por la raíz de esas velas. El ratio de "
                "información es la primera entre la segunda; sin desviación, no hay ratio."
            ),
            (
                "The difference at each bar, r - m. Its mean times the bars in a year; its "
                "sample standard deviation times the square root of those bars. The "
                "information ratio is the first over the second; without deviation, there is "
                "no ratio."
            ),
        ),
        limits=(
            (
                "Una estrategia que solo está dentro a ratos tiene mucho tracking error frente "
                "a mantener aunque no asuma más riesgo: el ratio mide separación, no riesgo."
            ),
            (
                "A strategy that is only in now and then has a large tracking error against "
                "holding even when it takes no more risk: the ratio measures departure, not "
                "risk."
            ),
        ),
        references=(_GRINOLD,),
        adrs=(94,),
    ),
    MethodNote(
        key="backtest_capture",
        area=Area.BACKTEST,
        title=("Captura alcista y bajista", "Up and down capture"),
        definition=(
            (
                "Qué parte de las subidas de mantener se quedó la estrategia y qué parte de "
                "sus caídas sufrió."
            ),
            (
                "What share of holding's rises the strategy kept and what share of its falls "
                "it bore."
            ),
        ),
        method=(
            (
                "En las velas en que mantener subió, el rendimiento medio de la estrategia "
                "entre el de mantener; lo mismo en las que bajó. Una captura alcista mayor "
                "que la bajista es lo que se busca."
            ),
            (
                "On the bars holding rose, the strategy's mean return over holding's; the "
                "same on the bars it fell. An up capture above the down capture is what one "
                "looks for."
            ),
        ),
        limits=(
            (
                "Medias aritméticas por vela, no rendimientos compuestos por mes como las "
                "publican los gestores. Sin velas de subida o de bajada, no hay captura."
            ),
            (
                "Arithmetic means per bar, not compounded monthly returns as fund managers "
                "publish them. Without bars that rose or fell, there is no capture."
            ),
        ),
        adrs=(94,),
    ),
    MethodNote(
        key="backtest_years",
        area=Area.BACKTEST,
        title=("Año a año", "Year by year"),
        definition=(
            (
                "El rendimiento de la estrategia y el de mantener en cada año natural, y su "
                "diferencia."
            ),
            ("The strategy's return and holding's in each calendar year, and their difference."),
        ),
        method=(
            (
                "Cada uno, compuesto con los rendimientos de las velas del año, desde la "
                "segunda vela del backtest. Un año es parcial si no tiene velas en enero y "
                "en diciembre."
            ),
            (
                "Each compounded from the returns of the year's bars, from the backtest's "
                "second bar. A year is partial unless it has bars in January and December."
            ),
        ),
        limits=(
            (
                "Un año bueno no dice nada solo: lo que cuenta es cuántos lo son y si la "
                "ventaja se concentra en uno."
            ),
            (
                "One good year says nothing alone: what counts is how many are and whether "
                "the edge is concentrated in one."
            ),
        ),
        adrs=(94,),
    ),
    MethodNote(
        key="copy_leader",
        area=Area.BACKTEST,
        title=("Lo que ganó el líder", "What the leader earned"),
        definition=(
            (
                "El resultado de las operaciones del líder a sus propios precios, en el mismo "
                "periodo de velas que la copia: el techo de lo que copiarle podría dar."
            ),
            (
                "The result of the leader's trades at their own prices, over the same bars as "
                "the copy: the ceiling of what copying them could earn."
            ),
        ),
        method=(
            (
                "Cada ida y vuelta, de no tener nada a no tener nada, rinde lo vendido entre lo "
                "comprado, menos uno; las idas y vueltas se encadenan, como si el líder pusiera "
                "todo en cada una, y la que sigue abierta al final se valora al último cierre. "
                "Las ventas de más de lo que el registro le ve se cuentan aparte: son de una "
                "posición anterior al registro y no se inventa a qué precio se compró."
            ),
            (
                "Each round trip, from holding nothing to holding nothing, earns what was sold "
                "over what was bought, minus one; the trips are compounded, as if the leader "
                "put everything in each, and the one still open at the end is valued at the "
                "last close. Sales of more than the log shows the leader holding are counted "
                "apart: they are of a position from before the log, and the price it was "
                "bought at is not made up."
            ),
        ),
        limits=(
            (
                "Es antes de los costes del líder, que no se conocen, y sin dividendos (los "
                "precios de sus operaciones no los llevan). Si eliges al líder por lo bien que "
                "le fue en este mismo periodo, su resultado es una selección, no una ventaja: "
                "solo un periodo posterior al que te hizo elegirlo dice si copiarle funciona."
            ),
            (
                "It is before the leader's costs, which are not known, and without dividends "
                "(the prices of their trades do not carry them). If you chose the leader for "
                "how well they did over this very period, their result is a selection, not an "
                "edge: only a period after the one that made you choose them says whether "
                "copying them works."
            ),
        ),
        adrs=(62,),
    ),
    MethodNote(
        key="copy_gap",
        area=Area.BACKTEST,
        title=(
            "De lo que ganó el líder a lo que gana la copia",
            "From what the leader earned to what the copy earns",
        ),
        definition=(
            (
                "Lo que le quitan a la copia las velas, los costes y cada vela de retraso, "
                "medido por separado: la diferencia entre el líder y la copia es la suma de "
                "las tres."
            ),
            (
                "What the bars, the costs and each bar of delay take from the copy, measured "
                "one by one: the gap between the leader and the copy is the sum of the three."
            ),
        ),
        method=(
            (
                "Cada operación se copia a la apertura de la primera vela que empieza después "
                "de publicarse (una vela diaria, no antes de la medianoche de su mercado), con "
                "el mismo motor que cualquier backtest y todo el capital en cada posición. Las "
                "velas: el líder menos la copia sin retraso y sin costes. Los costes: esa copia "
                "menos la misma con los costes del mercado. El retraso: la copia sin retraso "
                "menos la de esperar n velas más, con costes."
            ),
            (
                "Each trade is copied at the open of the first bar that starts after it is "
                "published (a daily bar, not before its market's midnight), by the same engine "
                "as any backtest and with all the capital in each position. The bars: the "
                "leader minus the copy without delay or costs. The costs: that copy minus the "
                "same with the market's costs. The delay: the copy without delay minus the one "
                "that waits n more bars, with costs."
            ),
        ),
        limits=(
            (
                "Copia el sentido, no el tamaño: una venta parcial no se copia. Una vela "
                "diaria puede llegar una sesión tarde si la operación se publicó antes de la "
                "apertura del mismo día, porque no se sabe a qué hora abre. Pocas idas y "
                "vueltas no dicen si el líder tiene ventaja; para eso está la robustez."
            ),
            (
                "It copies the direction, not the size: a partial sale is not copied. A daily "
                "bar can come one session late if the trade was published before the same "
                "day's open, because when it opens is not known. A few round trips do not say "
                "whether the leader has an edge; that is what robustness is for."
            ),
        ),
        adrs=(49, 62),
    ),
    MethodNote(
        key="copy_coverage",
        area=Area.BACKTEST,
        title=("Lo que no se pudo copiar", "What could not be copied"),
        definition=(
            (
                "Las operaciones del registro que la copia no usa, contadas en vez de "
                "rellenadas o borradas."
            ),
            (
                "The trades of the log the copy does not use, counted instead of filled in or "
                "removed."
            ),
        ),
        method=(
            (
                "Fuera de las velas: ejecutadas antes de la primera o después de la última. "
                "Sin vela para copiarlas: publicadas cuando ya no quedaba una apertura "
                "posterior. Precio fuera de la vela: un precio del líder fuera del mínimo y el "
                "máximo de la vela en que operó, sin ajustar."
            ),
            (
                "Outside the bars: executed before the first one or after the last. No bar to "
                "copy them at: published when no later open was left. Price outside its bar: "
                "a price of the leader outside the low and the high of the bar it traded in, "
                "unadjusted."
            ),
        ),
        limits=(
            (
                "Un precio fuera de la vela puede ser otro mercado (otro pool, otra bolsa), "
                "otra unidad o un error: se avisa, no se corrige. Sin máximos y mínimos no se "
                "puede comprobar, y se dice."
            ),
            (
                "A price outside its bar can be another market (another pool, another "
                "exchange), another unit or a mistake: it is reported, not corrected. Without "
                "highs and lows it cannot be checked, and that is said."
            ),
        ),
        adrs=(62,),
    ),
    MethodNote(
        key="exposure",
        area=Area.BACKTEST,
        title=("Exposición", "Exposure"),
        definition=(
            "La proporción del tiempo con una posición abierta.",
            "The share of the time with a position open.",
        ),
        method=(
            "Las velas que cerraron con posición entre el total de velas del backtest.",
            "The bars that closed with a position open over all the bars of the backtest.",
        ),
        limits=(
            "No dice el tamaño de la posición ni su sentido (largo o corto).",
            "It says neither the size of the position nor its side (long or short).",
        ),
        adrs=(49,),
    ),
    MethodNote(
        key="turnover",
        area=Area.BACKTEST,
        title=("Rotación", "Turnover"),
        definition=(
            "Cuánto se negoció respecto al capital: más rotación, más costes.",
            "How much was traded relative to the capital: more turnover, more costs.",
        ),
        method=(
            (
                "En un backtest, el nominal de todas sus ejecuciones entre el capital inicial. "
                "En una cartera, la suma del peso negociado en un sentido en cada rebalanceo."
            ),
            (
                "In a backtest, the notional of all its fills over the initial capital. In a "
                "portfolio, the sum of the one-way weight traded at each rebalance."
            ),
        ),
        limits=(
            (
                "No es un coste: lo que cuesta depende de la comisión, el impuesto y el "
                "deslizamiento de cada mercado."
            ),
            (
                "It is not a cost: what it costs depends on each market's commission, tax and "
                "slippage."
            ),
        ),
        adrs=(13, 49),
    ),
    MethodNote(
        key="trade_statistics",
        area=Area.BACKTEST,
        title=("Estadísticas de las operaciones", "Trade statistics"),
        definition=(
            (
                "Cómo fueron las operaciones: cuántas, qué proporción ganó, cuánto ganaron y "
                "perdieron de media, el factor de beneficio, cuántas velas duraron y la mejor y "
                "la peor."
            ),
            (
                "How the trades went: how many, what share won, how much they won and lost on "
                "average, the profit factor, how many bars they lasted and the best and the "
                "worst."
            ),
        ),
        method=(
            (
                "Sobre la rentabilidad de cada operación, neta de costes. El factor de "
                "beneficio es el dinero ganado entre el perdido: infinito sin pérdidas, sin "
                "definir sin operaciones."
            ),
            (
                "On each trade's return, net of costs. The profit factor is the money won over "
                "the money lost: infinite without losses, undefined without trades."
            ),
        ),
        limits=(
            (
                "Con pocas operaciones dicen poco: un 60\u00a0% de aciertos en diez operaciones "
                "es compatible con el azar."
            ),
            (
                "With few trades they say little: 60% winners out of ten trades is compatible "
                "with chance."
            ),
        ),
        adrs=(49,),
    ),
    MethodNote(
        key="costs",
        area=Area.BACKTEST,
        title=("Costes de negociación", "Trading costs"),
        definition=(
            (
                "Lo que costó operar: comisión, impuestos sobre compras, deslizamiento, funding "
                "de los perpetuos y préstamo de los cortos, por operación y en total; y los "
                "perfiles de cada mercado de los que salen."
            ),
            (
                "What trading cost: commission, taxes on purchases, slippage, the funding of "
                "perpetuals and the borrow of shorts, per trade and in total; and the profiles "
                "of each market they come from."
            ),
        ),
        method=(
            (
                "Cada comisión e impuesto lleva su fuente y su fecha; un impuesto, sus tipos en "
                "el tiempo (se paga el vigente cada día). La comisión es la tarifa taker del "
                "exchange o, en bolsa, un supuesto de broker declarado como tal, con su mínimo "
                "por orden. El funding sale de los tipos publicados y el préstamo de un corto, "
                "de una tarifa anual supuesta. Un funding, préstamo o impuesto desconocido no "
                "es cero: el backtest se rechaza."
            ),
            (
                "Every commission and tax carries its source and its date; a tax, its rates "
                "over time (each day pays the one in force). The commission is the exchange's "
                "taker fee or, on a stock exchange, a broker assumption declared as such, with "
                "its minimum per order. The funding comes from the published rates and a "
                "short's borrow from an assumed yearly fee. An unknown funding, borrow or tax "
                "is not zero: the backtest is refused."
            ),
        ),
        limits=(
            (
                "Lo que un perfil no modela se lista con él (el impuesto belga, que depende de "
                "la residencia). No incluye los impuestos sobre las ganancias del inversor."
            ),
            (
                "What a profile does not model is listed with it (Belgium's tax, which depends "
                "on residence). It excludes the taxes on the investor's gains."
            ),
        ),
        adrs=(49, 51),
    ),
    MethodNote(
        key="strategy_comparison",
        area=Area.BACKTEST,
        title=("Comparación de estrategias", "Strategy comparison"),
        definition=(
            (
                "De dos a cuatro estrategias operadas sobre las mismas velas con los mismos "
                "costes y comparadas por pares: cuánto se parecen sus retornos (la correlación "
                "vela a vela) y cuál es mejor, si alguna. El par menos correlacionado es el que "
                "más diversifica: dos estrategias rentables que se mueven juntas son una sola "
                "fuente de retorno."
            ),
            (
                "Two to four strategies traded on the same bars with the same costs and "
                "compared in pairs: how much their returns resemble each other (the "
                "correlation bar by bar) and which one is better, if any. The least correlated "
                "pair diversifies most: two profitable strategies that move together are a "
                "single source of return."
            ),
        ),
        method=(
            (
                "Cada estrategia se opera como un backtest, sobre una sola descarga de las "
                "velas. Se miden en las velas en que todas tienen retorno; la correlación es la "
                "de Pearson de esos retornos y no se mide si una estrategia nunca se movió. Los "
                "pares cuya diferencia no se pudo medir se cuentan aparte."
            ),
            (
                "Each strategy is traded as a backtest, on a single download of the bars. They "
                "are measured on the bars where all of them have a return; the correlation is "
                "Pearson's of those returns and it is not measured when a strategy never "
                "moved. The pairs whose difference could not be measured are counted apart."
            ),
        ),
        limits=(
            (
                "Compara en una sola historia: lo que dice vale para esas velas y ese mercado. "
                "Dos estrategias poco correlacionadas en el pasado pueden dejar de estarlo en "
                "una crisis. Que ninguna lidere no significa que sean iguales, sino que estas "
                "velas no bastan para distinguirlas."
            ),
            (
                "It compares on a single history: what it says holds for those bars and that "
                "market. Two strategies little correlated in the past can stop being so in a "
                "crisis. No leader does not mean they are equal, only that these bars are not "
                "enough to tell them apart."
            ),
        ),
        adrs=(80,),
    ),
    # ── Robustness ──
    MethodNote(
        key="robustness_score",
        area=Area.ROBUSTNESS,
        title=("Puntuación y veredicto de robustez", "Robustness score and verdict"),
        definition=_SCORE_DEFINITION,
        method=_SCORE_METHOD,
        limits=(
            (
                "Los pesos y umbrales se eligieron en mundos sintéticos de verdad conocida "
                "(véase la calibración del veredicto): allí mantienen los falsos positivos en "
                "el 5\u00a0% o por debajo; en datos reales, con otra dinámica, nada lo "
                "garantiza. Un veredicto guardado antes de la calibración conserva los pesos "
                "y umbrales con que se dio, los de CryptoWorld. No es una recomendación de "
                "inversión."
            ),
            (
                "The weights and thresholds were chosen on synthetic worlds whose truth is "
                "known (see the calibration of the verdict): there they keep false positives "
                "at 5% or below; on real data, with other dynamics, nothing guarantees it. A "
                "verdict stored before the calibration keeps the weights and thresholds it "
                "was given with, CryptoWorld's. It is not investment advice."
            ),
        ),
        adrs=(54, 55, 58),
    ),
    MethodNote(
        key="pbo",
        area=Area.ROBUSTNESS,
        title=("Probabilidad de sobreajuste (PBO)", "Probability of backtest overfitting (PBO)"),
        definition=(
            (
                "Con qué frecuencia la configuración que mejor sale dentro de muestra queda por "
                "debajo de la mediana fuera de ella. Cerca de 0, la búsqueda elige bien; por "
                "encima de 0,5, peor que el azar."
            ),
            (
                "How often the configuration that does best in sample ranks below the median "
                "out of sample. Near 0, the search chooses well; above 0.5, worse than chance."
            ),
        ),
        method=(
            (
                "Validación cruzada combinatoriamente simétrica (CSCV): los retornos de todas "
                "las configuraciones, vela a vela, se parten en S bloques; en cada combinación "
                "de la mitad de los bloques se elige la mejor por Sharpe y se mira su rango en "
                "los demás. El PBO es la proporción de combinaciones en que queda en la mitad "
                "inferior."
            ),
            (
                "Combinatorially symmetric cross-validation (CSCV): the returns of every "
                "configuration, bar by bar, are split into S blocks; in each combination of "
                "half the blocks the best by Sharpe ratio is chosen and its rank in the rest "
                "is read. The PBO is the share of combinations where it lands in the lower "
                "half."
            ),
        ),
        limits=(
            (
                "Necesita varias configuraciones con velas en común y depende del número de "
                "bloques; mide la búsqueda, no la estrategia elegida."
            ),
            (
                "It needs several configurations with bars in common and depends on the "
                "number of blocks; it measures the search, not the strategy chosen."
            ),
        ),
        references=(_BAILEY_PBO,),
        adrs=(53,),
    ),
    MethodNote(
        key="deflated_sharpe",
        area=Area.ROBUSTNESS,
        title=("Sharpe deflactado (DSR)", "Deflated Sharpe ratio (DSR)"),
        definition=(
            (
                "La probabilidad de que el Sharpe elegido sea real una vez descontada la "
                "suerte de la búsqueda: el PSR contra el mejor Sharpe que darían N pruebas sin "
                "ventaja."
            ),
            (
                "The probability that the chosen Sharpe ratio is real once the luck of the "
                "search is discounted: the PSR against the best Sharpe ratio N trials without "
                "edge would give."
            ),
        ),
        method=(
            (
                "El umbral es el máximo esperado de N Sharpes sin ventaja, con la varianza de "
                "los Sharpes de las pruebas muestreadas. N es el número de pruebas declaradas, "
                "también las que nunca operaron, y nunca menos que las muestreadas."
            ),
            (
                "The threshold is the expected maximum of N Sharpe ratios without edge, with "
                "the variance of the Sharpe ratios of the trials sampled. N is the number of "
                "trials declared, those that never traded included, and never fewer than the "
                "trials sampled."
            ),
        ),
        limits=(
            (
                "Depende de declarar con honestidad cuántas pruebas se hicieron: lo probado y "
                "olvidado también cuenta."
            ),
            (
                "It depends on declaring honestly how many trials were made: what was tried "
                "and forgotten counts too."
            ),
        ),
        references=(_BAILEY_DSR,),
        adrs=(53,),
    ),
    MethodNote(
        key="walk_forward",
        area=Area.ROBUSTNESS,
        title=("Walk-forward", "Walk-forward"),
        definition=(
            (
                "La estrategia antes y después de cada corte de su historia: si lo que ganaba "
                "dentro de muestra se mantiene fuera. La eficiencia es el Sharpe medio fuera "
                "de muestra entre el de dentro."
            ),
            (
                "The strategy before and after each cut of its history: whether what it earned "
                "in sample holds out of sample. The efficiency is the mean out-of-sample Sharpe "
                "ratio over the in-sample one."
            ),
        ),
        method=(
            (
                "La historia se corta en tramos; cada tramo de prueba se mide con la estrategia "
                "fija o, si salió de una búsqueda, con la mejor reelegida antes de cada corte, "
                "calentando sus indicadores con las velas anteriores. Los tramos sin Sharpe no "
                "cuentan. Sin ventaja dentro de muestra, la eficiencia es 1 si gana fuera y 0 "
                "si no (la regla de CryptoWorld)."
            ),
            (
                "The history is cut into stretches; each test stretch is measured with the "
                "strategy fixed or, if it came from a search, with the best re-chosen before "
                "each cut, warming its indicators with the bars before. Stretches without a "
                "Sharpe ratio do not count. Without an in-sample edge, the efficiency is 1 if "
                "it earns out of sample and 0 if not (CryptoWorld's rule)."
            ),
        ),
        limits=(
            ("Es un solo camino por la historia: depende de dónde caen los cortes."),
            "It is a single path through history: it depends on where the cuts fall.",
        ),
        references=(_PARDO,),
        adrs=(53, 55),
    ),
    MethodNote(
        key="trade_bootstrap",
        area=Area.ROBUSTNESS,
        title=("Bootstrap de operaciones", "Trade bootstrap"),
        definition=(
            (
                "Qué habría pasado con otra mezcla y otro orden de las mismas operaciones: la "
                "probabilidad de beneficio y los percentiles de la rentabilidad final y de la "
                "máxima caída."
            ),
            (
                "What another mix and order of the same trades would have done: the chance of "
                "profit and the percentiles of the final return and of the maximum drawdown."
            ),
        ),
        method=(
            (
                "En cada simulación se remuestrean con reemplazo tantas rentabilidades de "
                "operaciones como hubo y se componen; la probabilidad de beneficio es la "
                "proporción de simulaciones que acaban en positivo."
            ),
            (
                "Each simulation resamples with replacement as many trade returns as there "
                "were and compounds them; the chance of profit is the share of simulations "
                "that end positive."
            ),
        ),
        limits=(
            (
                "Supone operaciones independientes: una racha de suerte la infla, y no ve en "
                "qué régimen de mercado se dio cada operación."
            ),
            (
                "It assumes independent trades: a lucky streak inflates it, and it does not "
                "see the market regime each trade happened in."
            ),
        ),
        adrs=(53,),
    ),
    MethodNote(
        key="permutation",
        area=Area.ROBUSTNESS,
        title=("Prueba de permutación", "Permutation test"),
        definition=(
            (
                "Si la estrategia gana por el orden de los movimientos del mercado o por azar: "
                "el p-valor es la proporción de barajados de la historia en que gana tanto o "
                "más."
            ),
            (
                "Whether the strategy earns from the order of the market's moves or by chance: "
                "the p-value is the share of shuffles of the history where it earns as much or "
                "more."
            ),
        ),
        method=(
            (
                "Se barajan velas enteras con su forma (cada vela abre en el cierre anterior), "
                "con el mismo calendario y los mismos retornos, y en cada barajado se mide el "
                "Sharpe. Si la estrategia salió de una búsqueda, cada barajado puntúa la mejor "
                "de la búsqueda (Masters; el reality check de White). p = (barajados que la "
                "igualan o superan + 1) / (barajados + 1); un barajado sin operaciones cuenta "
                "como no ganar nada."
            ),
            (
                "Whole bars are shuffled with their shape (each bar opens at the previous "
                "close), keeping the calendar and the returns, and the Sharpe ratio is measured "
                "on each shuffle. If the strategy came from a search, each shuffle scores the "
                "best of the search (Masters; White's reality check). p = (shuffles that match "
                "or beat it + 1) / (shuffles + 1); a shuffle without trades counts as earning "
                "nothing."
            ),
        ),
        limits=(
            (
                "Destruye la autocorrelación y los regímenes, no solo la ventaja; con n "
                "barajados el p-valor no baja de 1/(n + 1)."
            ),
            (
                "It destroys the autocorrelation and the regimes, not only the edge; with n "
                "shuffles the p-value cannot go below 1/(n + 1)."
            ),
        ),
        references=(_WHITE, _MASTERS),
        adrs=(53, 55),
    ),
    MethodNote(
        key="permutation_null",
        area=Area.ROBUSTNESS,
        title=("Percentil frente a su nulo", "Percentile against its null"),
        definition=(
            (
                "Dónde queda el Sharpe de la estrategia entre los de sus barajados: la "
                "proporción de barajados a los que supera. Un 95 % supera al 95 % de ellos. El "
                "histograma es ese nulo, con la estrategia marcada."
            ),
            (
                "Where the strategy's Sharpe ratio stands among those of its shuffles: the "
                "share of shuffles it beats. 95 % beats 95 % of them. The histogram is that "
                "null, with the strategy marked."
            ),
        ),
        method=(
            (
                "Los mismos barajados que la prueba de permutación: en cada uno, el mejor "
                "Sharpe anualizado de la estrategia y, si salió de una búsqueda, de las demás "
                "que la búsqueda puntuó. Percentil = 1 - (barajados que la igualan o superan) / "
                "barajados. Un barajado sin operaciones no tiene Sharpe y no se dibuja, pero "
                "cuenta como no ganar nada, igual que en el p-valor, que es el mismo recuento "
                "con la historia real sumada a cada lado: p = (n·(1 - percentil) + 1) / (n + 1)."
            ),
            (
                "The same shuffles as the permutation test: on each, the best annualised Sharpe "
                "ratio of the strategy and, if it came from a search, of the others the search "
                "scored. Percentile = 1 - (shuffles that match or beat it) / shuffles. A "
                "shuffle without trades has no Sharpe ratio and is not drawn, but counts as "
                "earning nothing, as in the p-value, which is the same count with the real "
                "history added on each side: p = (n·(1 - percentile) + 1) / (n + 1)."
            ),
        ),
        limits=(
            (
                "No es la probabilidad de que haya ventaja: dice lo raro que es el resultado si "
                "el orden de la historia no importara. Con n barajados avanza a saltos de 1/n, "
                "y un 100 % solo dice que superó a todos los que se probaron. Hereda los "
                "límites de la permutación: también destruye la autocorrelación y los "
                "regímenes."
            ),
            (
                "It is not the probability of an edge: it says how rare the result is if the "
                "order of the history did not matter. With n shuffles it moves in steps of "
                "1/n, and 100 % only says it beat every one tried. It inherits the "
                "permutation's limits: it destroys the autocorrelation and the regimes too."
            ),
        ),
        references=(_WHITE, _MASTERS),
        adrs=(53, 55),
    ),
    MethodNote(
        key="lookahead",
        area=Area.ROBUSTNESS,
        title=("Fuga de información futura", "Look-ahead"),
        definition=(
            (
                "Si las señales del backtest leían velas que aún no existían. Cualquier fuga "
                "invalida el resultado."
            ),
            (
                "Whether the backtest's signals read bars that did not exist yet. Any leak "
                "invalidates the result."
            ),
        ),
        method=(
            (
                "Se recalculan las señales con las velas hasta una muestra de posiciones y se "
                "comparan con las de la historia completa: una señal que cambia cuando existen "
                "velas posteriores las estaba leyendo. Se dice cuántas posiciones se "
                "comprobaron y en cuántas hubo fuga."
            ),
            (
                "The signals are recomputed with the bars up to a sample of positions and "
                "compared with those of the whole history: a signal that changes once later "
                "bars exist was reading them. It says how many positions were checked and how "
                "many leaked."
            ),
        ),
        limits=(
            (
                "Es una muestra, no todas las velas. Si no pudo comprobar ninguna, no aprueba: "
                "queda sin medir."
            ),
            (
                "It is a sample, not every bar. If it could check none, it does not pass: it "
                "stays unmeasured."
            ),
        ),
        adrs=(54,),
    ),
    MethodNote(
        key="recursive_drift",
        area=Area.ROBUSTNESS,
        title=("Deriva recursiva", "Recursive drift"),
        definition=(
            (
                "Cuánto cambia un indicador según dónde empiece su historia. Uno recursivo (una "
                "EMA, el RSI de Wilder) arrastra su semilla; uno de ventana (una SMA), no."
            ),
            (
                "How much an indicator changes with where its history starts. A recursive one "
                "(an EMA, Wilder's RSI) drags its seed along; a window one (an SMA) does not."
            ),
        ),
        method=(
            (
                "El indicador se calcula empezando varias velas más tarde y se compara en las "
                "mismas fechas con el de la historia completa, desde la primera vela operada: "
                "la mayor diferencia, relativa a su nivel. Por encima del 5\u00a0%, es "
                "inestable."
            ),
            (
                "The indicator is computed starting several bars later and compared on the "
                "same dates with that of the whole history, from the first bar traded: the "
                "largest difference, relative to its level. Above 5%, it is unstable."
            ),
        ),
        limits=(
            "Mide la sensibilidad al inicio, no si el indicador sirve.",
            "It measures the sensitivity to the start, not whether the indicator is useful.",
        ),
        adrs=(54,),
    ),
    MethodNote(
        key="null_worlds",
        area=Area.ROBUSTNESS,
        title=("Mundos nulos", "Null worlds"),
        definition=(
            (
                "Cuántas veces el veredicto llama robusta a una estrategia en mundos "
                "construidos sin ventaja: la tasa de falsos positivos del propio procedimiento, "
                "que debe quedar en el 5\u00a0% o por debajo."
            ),
            (
                "How often the verdict calls a strategy robust in worlds built without edge: "
                "the false positive rate of the procedure itself, which must stay at 5% or "
                "below."
            ),
        ),
        method=(
            (
                "Desde una serie real se construyen mundos sin ventaja: paseos aleatorios con "
                "su volatilidad (martingalas), bootstrap estacionario y permutación por bloques "
                "de sus retornos sin media. Se prueba cada estrategia clásica sola y la mejor "
                "de ellas como la elegiría una búsqueda; la tasa lleva su intervalo de Wilson y "
                "la CI nocturna falla si el intervalo entero supera el 5\u00a0%. La misma noche "
                "mide el otro error en mundos con inercia fuerte, donde las estrategias de "
                "tendencia tienen ventaja: falla si las aprueba sin duda menos de la mitad de "
                "las veces."
            ),
            (
                "Worlds without edge are built from a real series: random walks with its "
                "volatility (martingales), stationary bootstraps and block permutations of its "
                "demeaned returns. Every classic strategy is tested alone, and the best of "
                "them as a search would choose it; the rate carries its Wilson interval and "
                "the nightly CI fails if the whole interval is above 5%. The same night measures "
                "the other error on worlds with strong momentum, where the trend strategies have "
                "an edge: it fails if it approves them less than half the time beyond doubt."
            ),
        ),
        limits=(
            (
                "Mide el procedimiento en esos mundos, no en todos los posibles, y no dice que "
                "una estrategia aprobada tenga ventaja."
            ),
            (
                "It measures the procedure in those worlds, not in every possible one, and it "
                "does not say that an approved strategy has an edge."
            ),
        ),
        references=(_POLITIS, _WILSON, _BAILEY_AMS),
        adrs=(56,),
    ),
    MethodNote(
        key="retest_cascade",
        area=Area.ROBUSTNESS,
        title=("Cascada de retests", "Retest cascade"),
        definition=(
            (
                "Lo que el resultado de una estrategia necesita para sostenerse: el mismo "
                "backtest con ruido en los precios, empezando la historia más tarde, perdiendo "
                "operaciones, con sus parámetros movidos y repartido en el tiempo. Cada retest "
                "aprueba, suspende o no pudo medir; la estrategia sobrevive si ninguno suspende "
                "y todos midieron."
            ),
            (
                "What a strategy's result needs to hold: the same backtest with noise on the "
                "prices, with the history started later, with trades missed, with its "
                "parameters moved and spread over time. Each retest passes, fails or could not "
                "measure; the strategy survives when none failed and all measured."
            ),
        ),
        method=(
            (
                "Unos treinta backtests con los mismos costes, capital, funding y primera vela "
                "que el original. Los sorteos (ruido, operaciones perdidas, vecinas) salen de "
                "una semilla: repetirla da lo mismo. Además reparte el resultado por régimen de "
                "volatilidad, que se informa sin aprobar ni suspender."
            ),
            (
                "About thirty backtests with the original's costs, capital, funding and first "
                "bar. The draws (noise, trades missed, neighbours) come from one seed: repeating "
                "it gives the same. It also splits the result by volatility regime, which it "
                "reports without passing or failing."
            ),
        ),
        limits=(
            (
                "Informa; no ordena ni filtra, y no es el veredicto de robustez: no corrige por "
                "cuántas estrategias se probaron. Un retest que no pudo medir (pocas velas, "
                "pocas operaciones o una estrategia que no operó) no aprueba; CryptoWorld lo "
                "daba por aprobado."
            ),
            (
                "It reports; it neither ranks nor filters, and it is not the robustness "
                "verdict: it does not correct for how many strategies were tried. A retest that "
                "could not measure (too few bars or trades, or a strategy that never traded) "
                "does not pass; CryptoWorld passed it."
            ),
        ),
        adrs=(63,),
    ),
    MethodNote(
        key="retest_noise",
        area=Area.ROBUSTNESS,
        title=("Retest de ruido", "Noise retest"),
        definition=(
            (
                "Si la estrategia sigue ganando cuando los precios se mueven un poco: su Sharpe "
                "en historias con ruido, la proporción de ellas en que es positivo y cuánto se "
                "lleva el ruido de la mediana. Aprueba si es positivo en al menos el 60\u00a0% "
                "de las historias."
            ),
            (
                "Whether the strategy still earns when the prices move a little: its Sharpe "
                "ratio on histories with noise, the share of them where it is positive and how "
                "much of the median the noise takes. It passes if it is positive in at least "
                "60% of the histories."
            ),
        ),
        method=(
            (
                "El cierre, el máximo y el mínimo se mueven con un mismo ruido normal y la "
                "apertura con otro, con una desviación del 25\u00a0% del rango medio de una "
                "vela (sin rangos, del movimiento medio entre cierres); después se ajustan para "
                "que la vela siga siendo una vela. La degradación es (observado - mediana) / "
                "|observado|."
            ),
            (
                "The close, the high and the low move by one normal draw and the open by "
                "another, with a standard deviation of 25% of a bar's mean range (without "
                "ranges, of the mean move between closes); then they are adjusted so that the "
                "bar is still a bar. The degradation is (observed - median) / |observed|."
            ),
        ),
        limits=(
            (
                "El ruido es independiente vela a vela: no imita rachas ni cambios de régimen. "
                "Una historia en la que no operó no tiene Sharpe: cuenta en la proporción, "
                "nunca como positiva, y no entra en las medias."
            ),
            (
                "The noise is independent bar by bar: it imitates neither streaks nor changes "
                "of regime. A history where it never traded has no Sharpe ratio: it counts in "
                "the share, never as positive, and enters no mean."
            ),
        ),
        adrs=(63,),
    ),
    MethodNote(
        key="retest_starting_bar",
        area=Area.ROBUSTNESS,
        title=("Retest de la vela de inicio", "Starting bar retest"),
        definition=(
            (
                "Si el resultado depende de dónde se cortó la historia: el Sharpe empezando 0, "
                "5, 11, 23 y 37 velas más tarde. Aprueba si es positivo en al menos el "
                "60\u00a0% de los inicios."
            ),
            (
                "Whether the result depends on where the history was cut: the Sharpe ratio "
                "starting 0, 5, 11, 23 and 37 bars later. It passes if it is positive in at "
                "least 60% of the starts."
            ),
        ),
        method=(
            (
                "Cada inicio corta la historia y los indicadores se calientan de nuevo desde "
                "él, como para quien empezó a mirar entonces; la primera vela operada se mueve "
                "lo mismo. Los desplazamientos son primos para no alinearse con una semana. Un "
                "inicio que deja menos de 60 velas para operar no se prueba."
            ),
            (
                "Each start cuts the history and the indicators warm up again from it, as for "
                "someone who started looking then; the first bar traded moves as much. The "
                "offsets are prime so as not to align with a week. A start that leaves fewer "
                "than 60 bars to trade is not tested."
            ),
        ),
        limits=(
            (
                "Cinco inicios son pocos: dicen si una alineación de la historia lo explica "
                "todo, no dan un intervalo."
            ),
            (
                "Five starts are few: they say whether one alignment of the history explains "
                "it all, they give no interval."
            ),
        ),
        adrs=(63,),
    ),
    MethodNote(
        key="retest_skipped_trades",
        area=Area.ROBUSTNESS,
        title=("Operaciones perdidas", "Skipped trades"),
        definition=(
            (
                "Si la estrategia sigue ganando cuando se pierde una de cada diez operaciones, "
                "como pasa en real (desconexiones, órdenes rechazadas): la proporción de 200 "
                "sorteos que siguen en beneficio, su mediana y su percentil 5. Aprueba con al "
                "menos el 60\u00a0%."
            ),
            (
                "Whether the strategy still earns when one trade in ten is missed, as happens "
                "live (disconnections, rejected orders): the share of 200 draws that stay in "
                "profit, their median and their 5th percentile. It passes with at least 60%."
            ),
        ),
        method=(
            (
                "En cada sorteo se quita al azar el 10\u00a0% de las operaciones y se suman las "
                "rentabilidades de las que quedan, como CryptoWorld suma su pnl_pct. Con menos "
                "de cinco operaciones no se mide."
            ),
            (
                "Each draw removes 10% of the trades at random and adds up the returns of the "
                "rest, as CryptoWorld adds its pnl_pct. With fewer than five trades it is not "
                "measured."
            ),
        ),
        limits=(
            (
                "Suma rentabilidades, no las compone, y una operación perdida no libera "
                "capital para otra."
            ),
            (
                "It adds returns, it does not compound them, and a trade missed frees no "
                "capital for another."
            ),
        ),
        adrs=(63,),
    ),
    MethodNote(
        key="retest_sensitivity",
        area=Area.ROBUSTNESS,
        title=("Sensibilidad a los parámetros", "Parameter sensitivity"),
        definition=(
            (
                "Si la estrategia gana también al lado: el Sharpe de 11 vecinas, la misma con "
                "sus números movidos un poco, frente al suyo. Aprueba si al menos la mitad de "
                "las vecinas tiene un Sharpe positivo."
            ),
            (
                "Whether the strategy also earns next door: the Sharpe ratio of 11 neighbours, "
                "the same strategy with its numbers moved a little, against its own. It passes "
                "if at least half of the neighbours have a positive Sharpe ratio."
            ),
        ),
        method=(
            (
                "Las vecinas son las de la robustez, con la misma semilla; una que el backtest "
                "rechaza no se prueba y se cuenta aparte. La degradación es la caída de la "
                "vecina mediana: (observado - mediana) / |observado|."
            ),
            (
                "The neighbours are the robustness controls', with the same seed; one the "
                "backtest refuses is not tested and is counted apart. The degradation is the "
                "drop of the median neighbour: (observed - median) / |observed|."
            ),
        ),
        limits=(
            (
                "Mide si vive en un pico estrecho, no corrige una búsqueda: once vecinas no "
                "deflactan nada. Un parámetro sin efecto da vecinas iguales y aprueba sin decir "
                "nada."
            ),
            (
                "It measures whether it lives on a narrow peak; it does not correct a search: "
                "eleven neighbours deflate nothing. A parameter without effect gives identical "
                "neighbours and passes without saying anything."
            ),
        ),
        references=(_PARDO,),
        adrs=(55, 63),
    ),
    MethodNote(
        key="retest_stability",
        area=Area.ROBUSTNESS,
        title=("Estabilidad en el tiempo", "Temporal stability"),
        definition=(
            (
                "Si el beneficio se reparte por la historia o llegó de una vez: la rentabilidad "
                "de diez periodos iguales, cuántos ganaron y qué parte de las ganancias se llevó "
                "el mejor. Es estable si gana al menos la mitad de los periodos y el mejor hizo "
                "menos de la mitad de lo ganado."
            ),
            (
                "Whether the profit is spread over the history or came at once: the return of "
                "ten equal periods, how many made money and what share of the gains the best "
                "one took. It is stable if at least half of the periods made money and the best "
                "one made less than half of the gains."
            ),
        ),
        method=(
            (
                "Los rendimientos del backtest se parten en diez tramos con el mismo número de "
                "velas y se compone cada uno; la concentración es el mejor periodo entre la "
                "suma de los periodos que ganaron."
            ),
            (
                "The backtest's returns are split into ten stretches with the same number of "
                "bars and each is compounded; the concentration is the best period over the "
                "sum of the periods that made money."
            ),
        ),
        limits=(
            (
                "Periodos iguales en velas, no en tiempo. Si ningún periodo ganó, no hay "
                "concentración y no es estable."
            ),
            (
                "Periods equal in bars, not in time. If no period made money there is no "
                "concentration, and it is not stable."
            ),
        ),
        references=(_PARDO,),
        adrs=(63,),
    ),
    MethodNote(
        key="volatility_regimes",
        area=Area.ROBUSTNESS,
        title=("Regímenes de volatilidad", "Volatility regimes"),
        definition=(
            (
                "Cada vela tranquila, normal o turbulenta según su volatilidad realizada, y el "
                "resultado de la estrategia en las velas de cada régimen: cuántas, su "
                "rentabilidad media y compuesta y su Sharpe por vela. Se informa: no aprueba ni "
                "suspende."
            ),
            (
                "Each bar calm, normal or turbulent by its realised volatility, and the "
                "strategy's result in the bars of each regime: how many, their mean and "
                "compounded return and their Sharpe ratio per bar. It is reported: it neither "
                "passes nor fails."
            ),
        ),
        method=(
            (
                "La volatilidad de una vela es la de los 20 rendimientos anteriores; por debajo "
                "del tercil inferior de la serie es tranquila y por encima del superior, "
                "turbulenta. Salir de un régimen exige pasar su umbral un 10\u00a0%, para que "
                "un mercado en la frontera no parpadee. El Sharpe de un régimen es la media "
                "entre la desviación del rendimiento de una vela, sin anualizar."
            ),
            (
                "A bar's volatility is that of the 20 returns before it; below the series' "
                "lower tercile it is calm and above the upper one, turbulent. Leaving a regime "
                "takes passing its threshold by 10%, so that a market at the border does not "
                "flicker. A regime's Sharpe ratio is the mean over the deviation of a bar's "
                "return, not annualised."
            ),
        ),
        limits=(
            (
                "Los umbrales usan toda la serie: describe una historia, no es una señal en "
                "vivo. Un régimen con menos de dos velas no tiene media ni Sharpe."
            ),
            (
                "The thresholds use the whole series: it describes a history, it is not a live "
                "signal. A regime with fewer than two bars has no mean nor Sharpe ratio."
            ),
        ),
        adrs=(63,),
    ),
    MethodNote(
        key="parameter_space",
        area=Area.ROBUSTNESS,
        title=("Espacio de parámetros (SPP)", "Parameter space (SPP)"),
        definition=(
            (
                "La mediana del Sharpe de todas las combinaciones de parámetros de la "
                "estrategia: lo que rinde sin haber elegido los números por buenos. Se compara "
                "con el mejor, que es lo que devolvería un optimizador, y con el suyo."
            ),
            (
                "The median Sharpe ratio of every combination of the strategy's parameters: "
                "what it earns without its numbers having been picked for being good. It is "
                "set against the best, which is what an optimiser would return, and against "
                "its own."
            ),
        ),
        method=(
            (
                "El espacio es el que busca el Laboratorio: cada número que sortea el "
                "generador, en su rango, con las lecturas iguales atadas. Una rejilla de "
                "valores igualmente espaciados por número; si pasa del tope, una muestra al "
                "azar de sus combinaciones. Cada una se prueba con el mismo backtest que la "
                "estrategia (costes, capital, funding y primera vela). Una que nunca operó no "
                "tiene Sharpe: cuenta y no es positiva; una que la gramática o el backtest "
                "rechaza no es estrategia y se cuenta aparte."
            ),
            (
                "The space is the one the Laboratory searches: every number the generator "
                "draws, within its range, with identical readings tied. A grid of evenly "
                "spaced values per number; past the cap, a random sample of its combinations. "
                "Each is tested with the same backtest as the strategy (costs, capital, "
                "funding and first bar). One that never traded has no Sharpe ratio: it counts "
                "and is not positive; one the grammar or the backtest refuses is no strategy "
                "and is counted apart."
            ),
        ),
        limits=(
            (
                "Una muestra de un espacio que puede tener millones: otra semilla da otra "
                "mediana. Sin umbral ni calibración, informa y no filtra. Un espacio amplio "
                "incluye combinaciones absurdas que bajan la mediana sin decir nada de la "
                "estrategia."
            ),
            (
                "A sample of a space that can hold millions: another seed gives another "
                "median. Without a threshold or calibration, it informs and does not filter. "
                "A wide space includes absurd combinations that lower the median without "
                "saying anything about the strategy."
            ),
        ),
        references=(_WALTON,),
        adrs=(64,),
    ),
    MethodNote(
        key="parameter_space_gap",
        area=Area.ROBUSTNESS,
        title=("Brecha y optimismo del mejor", "Gap and optimism of the best"),
        definition=(
            (
                "Cuánto del mejor resultado venía de acertar los parámetros: el mejor Sharpe "
                "menos la mediana. El optimismo es esa brecha sobre el tamaño del mejor."
            ),
            (
                "How much of the best result came from hitting the parameters: the best Sharpe "
                "ratio less the median. The optimism is that gap over the best's size."
            ),
        ),
        method=(
            (
                "Brecha = mejor - mediana; optimismo = brecha / |mejor|, sin valor si el mejor "
                "es cero. La posición de la estrategia es la fracción de combinaciones medidas "
                "por debajo de su Sharpe, y su brecha, su Sharpe menos la mediana."
            ),
            (
                "Gap = best - median; optimism = gap / |best|, with no value if the best is "
                "zero. The strategy's position is the share of measured combinations below "
                "its Sharpe ratio, and its gap, its Sharpe ratio less the median."
            ),
        ),
        limits=(
            (
                "Una brecha pequeña dice que el resultado no depende de un pico, no que haya "
                "ventaja: una estrategia que pierde en todo el espacio también la tiene "
                "pequeña."
            ),
            (
                "A small gap says the result does not hang on a peak, not that there is an "
                "edge: a strategy that loses across the whole space has a small one too."
            ),
        ),
        references=(_WALTON,),
        adrs=(64,),
    ),
    MethodNote(
        key="triple_barrier",
        area=Area.PREDICTION,
        title=("Triple barrera", "Triple barrier"),
        definition=(
            (
                "Qué llegó antes después de cada señal de entrada: el objetivo, el stop o el "
                "tiempo. Es la etiqueta con la que aprende el meta-modelo."
            ),
            (
                "What came first after each entry signal: the target, the stop or the time. "
                "It is the label the meta-model learns from."
            ),
        ),
        method=(
            (
                "El objetivo y el stop están a un múltiplo de la volatilidad de la señal (la "
                "desviación de los retornos anteriores), y la barrera vertical, a un número de "
                "velas. Un corto se etiqueta como corto. Una operación acierta si gana más que "
                "su ida y vuelta (comisiones, deslizamiento e impuesto). Una señal sin "
                "volatilidad todavía, con volatilidad cero o cuyo horizonte pasa del final de "
                "los datos no se etiqueta: se cuenta, nunca se rellena."
            ),
            (
                "The target and the stop are a multiple of the signal's volatility (the "
                "deviation of the returns before it) away, and the vertical barrier, a number "
                "of bars. A short is labelled as a short. A trade is right if it gains more "
                "than its round trip (commissions, slippage and tax). A signal with no "
                "volatility yet, a volatility of zero or a horizon past the end of the data is "
                "not labelled: it is counted, never filled in."
            ),
        ),
        limits=(
            (
                "Las barreras son un supuesto: otras distancias dan otras etiquetas. Las "
                "etiquetas de señales cercanas se solapan; el meta-modelo las pesa por su "
                "unicidad, pero no son independientes."
            ),
            (
                "The barriers are an assumption: other distances give other labels. The "
                "labels of nearby signals overlap; the meta-model weighs them by their "
                "uniqueness, but they are not independent."
            ),
        ),
        references=(_LOPEZ_AFML,),
        adrs=(65,),
    ),
    MethodNote(
        key="meta_model",
        area=Area.PREDICTION,
        title=("Meta-modelo", "Meta-model"),
        definition=(
            (
                "Un bosque aleatorio que aprende, del estado del mercado en cada señal, cuándo "
                "acierta la estrategia. No decide dónde entrar: eso lo decide la estrategia."
            ),
            (
                "A random forest that learns, from the state of the market at each signal, "
                "when the strategy is right. It does not decide where to enter: the strategy "
                "does."
            ),
        ),
        method=(
            (
                "Aprende de las primeras operaciones y se juzga en las últimas (un 30 %), tras "
                "purgar las que llegan al tramo de prueba y un embargo. Toma una operación si "
                "su probabilidad es de un medio o más. Su precisión se compara con la tasa de "
                "acierto de tomarlas todas: es utilizable si toma bastantes, la supera en el "
                "margen pedido y una prueba binomial unilateral, con las operaciones pesadas "
                "por su unicidad, la sitúa más allá del azar."
            ),
            (
                "It learns from the first trades and is judged on the last ones (30%), after "
                "purging those reaching into the test stretch and an embargo. It takes a trade "
                "if its probability is a half or more. Its precision is set against the hit "
                "rate of taking them all: it is usable if it takes enough, beats it by the "
                "margin asked and a one-sided binomial test, with the trades weighed by their "
                "uniqueness, puts it beyond luck."
            ),
        ),
        limits=(
            (
                "Un tramo de prueba con pocas operaciones da una prueba con poca potencia: un "
                "meta-modelo útil puede no pasarla. Se juzga una sola vez; si se repite con "
                "otras barreras o semillas hasta que pase, la prueba deja de valer."
            ),
            (
                "A test stretch with few trades gives a test with little power: a useful "
                "meta-model may fail it. It is judged once; repeated with other barriers or "
                "seeds until it passes, the test is no longer worth anything."
            ),
        ),
        references=(_LOPEZ_AFML,),
        adrs=(66,),
    ),
    MethodNote(
        key="conviction_sizing",
        area=Area.PREDICTION,
        title=("Dimensionado por convicción", "Conviction sizing"),
        definition=(
            (
                "La misma estrategia con cada posición del tamaño que da la probabilidad del "
                "meta-modelo, frente a su propio tamaño, en el tramo que el meta-modelo no vio."
            ),
            (
                "The same strategy with each position as large as the meta-model's probability "
                "says, against its own sizing, on the stretch the meta-model did not see."
            ),
        ),
        method=(
            (
                "La probabilidad de cada señal se lee al cierre de su vela y dimensiona la "
                "orden en la apertura siguiente; por debajo del suelo de convicción no se "
                "toma. Solo puede reducir una posición: su techo es el tamaño de la "
                "estrategia. Los dos backtests operan desde la primera vela de prueba, con los "
                "mismos costes, y se comparan por su Sharpe. Sin un meta-modelo utilizable no "
                "se aplica: filtrar con ruido es peor que no filtrar."
            ),
            (
                "Each signal's probability is read at its bar's close and sizes the order at "
                "the next open; below the conviction floor it is not taken. It can only shrink "
                "a position: its ceiling is the strategy's own size. Both backtests trade from "
                "the first test bar, with the same costs, and are compared by their Sharpe "
                "ratio. Without a usable meta-model it is not applied: filtering with noise is "
                "worse than not filtering."
            ),
        ),
        limits=(
            (
                "Un tramo corto: dos Sharpe sobre pocas operaciones pueden diferir por azar, y "
                "la comparación no lleva intervalo. Una estrategia que se dimensiona por el "
                "riesgo de su stop no se puede comparar: cambiarían dos cosas a la vez."
            ),
            (
                "A short stretch: two Sharpe ratios on few trades can differ by chance, and "
                "the comparison carries no interval. A strategy sized by the risk of its stop "
                "cannot be compared: two things would change at once."
            ),
        ),
        references=(_LOPEZ_AFML,),
        adrs=(66,),
    ),
    MethodNote(
        key="incubation_gate",
        area=Area.ROBUSTNESS,
        title=("Incubación", "Incubation"),
        definition=(
            (
                "Si una estrategia fijada antes de ver las velas con las que se la juzga se ha "
                "ganado el dinero real: días en marcha, operaciones cerradas, que no se haya "
                "degradado por el camino y que su equidad diaria sostenga una ventaja. Cada "
                "requisito dice lo que le falta (días y operaciones), así que un «no» es una "
                "fecha, no un atajo."
            ),
            (
                "Whether a strategy fixed before the bars it is judged on existed has earned "
                "real money: days running, trades closed, no decay along the way and a daily "
                "equity that supports an edge. Each requirement says what is still missing "
                "(days and trades), so a «no» is a date, not a way around it."
            ),
        ),
        method=(
            (
                "El servidor sella el momento en que recibe la estrategia, y el cliente nunca "
                "lo elige. Desde la primera vela que abre después, la estrategia se opera como "
                "en un backtest, con el calentamiento, los costes y el funding de su mercado; "
                "su historial empieza cuando tiene las tres velas que necesita un backtest, y "
                "lo que hicieron las anteriores se juzga entonces. Los días son los "
                "transcurridos desde ese momento hasta el juicio; una operación abierta al "
                "final no cuenta, ni su resultado. Se ha degradado en la primera vela en que, "
                "con las operaciones mínimas cerradas, cae desde su equidad más alta lo que "
                "dice la regla o pierde esa parte del capital; una vez degradada, lo sigue "
                "estando. La política solo puede pedir más que la de CryptoWorld (14 días, 5 "
                "operaciones, PSR del 95 %, una caída del 20 % o una pérdida del 10 %)."
            ),
            (
                "The server stamps the moment it receives the strategy, and the client never "
                "chooses it. From the first bar that opens after it, the strategy is traded as "
                "in a backtest, with its market's warm-up, costs and funding; its record starts "
                "once it has the three bars a backtest needs, and what the earlier ones did is "
                "judged then. The days are "
                "those elapsed from that moment to the judgement; a trade still open at the end "
                "does not count, nor does its result. It decays at the first bar at which, with "
                "the least trades closed, it falls from its highest equity as far as the rule "
                "says or loses that share of the capital; once decayed, it stays so. The policy "
                "can only ask more than CryptoWorld's (14 days, 5 trades, a 95% PSR, a 20% fall "
                "or a 10% loss)."
            ),
        ),
        limits=(
            (
                "Un mes de un mercado no es todos los mercados: la incubación dice que la "
                "estrategia funcionó desde que se fijó, no que siga funcionando. Fijar muchas "
                "estrategias y quedarse con la que aprueba vuelve a ser una búsqueda: todas "
                "quedan en el registro, que no se borra ni se cambia, para que se vea."
            ),
            (
                "A month of one market is not every market: incubation says the strategy "
                "worked since it was fixed, not that it keeps working. Fixing many strategies "
                "and keeping the one that passes is a search again: every one stays in the "
                "record, which is never deleted or changed, so that it shows."
            ),
        ),
        references=(_BAILEY_PSR,),
        adrs=(74, 75),
    ),
    MethodNote(
        key="incubation_evidence",
        area=Area.ROBUSTNESS,
        title=("Evidencia de la incubación", "Incubation evidence"),
        definition=(
            (
                "Si la equidad diaria desde que se fijó la estrategia sostiene una ventaja: "
                "la probabilidad de que su Sharpe verdadero supere la referencia (PSR) y, si "
                "aún no llega, cuántos días más harían falta al Sharpe observado."
            ),
            (
                "Whether the daily equity since the strategy was fixed supports an edge: the "
                "probability that its true Sharpe ratio beats the benchmark (PSR) and, if it "
                "does not yet, how many more days it would take at the Sharpe ratio observed."
            ),
        ),
        method=(
            (
                "Los retornos logarítmicos de la equidad al final de cada día, desde el capital "
                "inicial; un día sin vela es un hueco, no un cero. Con menos de 14 no se mide. "
                "El PSR usa el Sharpe diario, la asimetría y la curtosis completa, con la "
                "referencia anual llevada a días de 365. El historial mínimo es el número de "
                "días que harían falta en total para alcanzar el PSR pedido; los que faltan "
                "se publican solo hasta un año: más allá, a este ritmo no converge."
            ),
            (
                "The log returns of the equity at the end of each day, from the initial "
                "capital; a day without a bar is a gap, not a zero. With fewer than 14 it is "
                "not measured. The PSR uses the daily Sharpe ratio, the skewness and the full "
                "kurtosis, with the annual benchmark brought to days of 365. The minimum track "
                "record is the number of days it would take in all to reach the PSR asked for; "
                "the days missing are published only up to a year: beyond, at this pace it "
                "does not converge."
            ),
        ),
        limits=(
            (
                "Supone retornos diarios independientes. Una estrategia se juzga como una sola "
                "prueba: no corrige por haber fijado otras estrategias; una cartera, sí, por "
                "las carteras fijadas (familia). El historial mínimo se calcula con el Sharpe "
                "de hoy; si cambia, cambia la fecha."
            ),
            (
                "It assumes independent daily returns. A strategy is judged as a single trial: "
                "it does not correct for other strategies fixed; a portfolio does, for the "
                "portfolios fixed (family). The minimum track record uses today's Sharpe "
                "ratio; if that changes, so does the date."
            ),
        ),
        references=(_BAILEY_PSR,),
        adrs=(74, 75),
    ),
    MethodNote(
        key="incubation_promise",
        area=Area.ROBUSTNESS,
        title=("Frente a su backtest", "Against its backtest"),
        definition=(
            (
                "El Sharpe de lo que hizo desde que se fijó frente al de su backtest en los "
                "tres años anteriores, con los mismos costes: si lo que rinde hacia delante "
                "está por debajo de lo que prometía más allá del ruido."
            ),
            (
                "The Sharpe ratio of what it did since it was fixed against its backtest's "
                "over the three years before, with the same costs: whether what it earns "
                "forward is below what it promised beyond noise."
            ),
        ),
        method=(
            (
                "Los dos, sobre rendimientos diarios y anualizados con las sesiones de su "
                "mercado. Cada uno tiene su error, con su asimetría y su curtosis (Mertens), "
                "y como los periodos no se solapan, el error de la diferencia suma los dos. "
                "La banda es donde caería el Sharpe hacia delante, a las longitudes medidas, "
                "si hubiera mantenido el de su backtest; «por debajo» pide p < 0,05 de una "
                "cola. La retención es el cociente de los dos, solo con un backtest "
                "positivo. Hacen falta 20 rendimientos en cada uno. En una cartera, su "
                "backtest son sus estrategias en esos tres años, cada una con su parte del "
                "capital y unidas en las sesiones que comparten, como lo que hace hacia delante."
            ),
            (
                "Both over daily returns, annualised with the sessions of its market. Each "
                "has its error, with its skewness and kurtosis (Mertens), and as the periods "
                "do not overlap, the gap's error adds the two. The band is where the forward "
                "Sharpe ratio would fall, at the lengths measured, had it kept its "
                "backtest's; «below» asks a one-sided p < 0.05. The retention is the ratio "
                "of the two, only with a positive backtest. Each needs 20 returns. For a "
                "portfolio, its backtest is its strategies over those three years, each with "
                "its share of the capital and joined on the sessions they share, as its "
                "forward record is."
            ),
        ),
        limits=(
            (
                "No entra en la puerta: una estrategia por debajo de su backtest puede haber "
                "ganado. Un backtest elegido entre muchos promete de más, así que quedar por "
                "debajo es lo esperable; lo que dice es cuánto creer al backtest. Con pocas "
                "semanas hacia delante la banda es tan ancha que casi nada queda fuera."
            ),
            (
                "It does not enter the gate: a strategy below its backtest may still have "
                "earned. A backtest chosen among many overpromises, so falling below it is "
                "what to expect; what it says is how far to trust the backtest. With a few "
                "weeks forward the band is so wide that almost nothing falls outside it."
            ),
        ),
        references=(_MERTENS, _LO),
        adrs=(74, 95, 96),
    ),
    MethodNote(
        key="incubation_family",
        area=Area.ROBUSTNESS,
        title=("Familia de carteras fijadas", "Family of fixed portfolios"),
        definition=(
            (
                "Cuántas carteras había fijado su propietario cuando pidió el juicio, esta "
                "incluida, y el PSR que por eso debe alcanzar cada una: quien fija varias y "
                "se queda con la que aprueba ha elegido entre todas."
            ),
            (
                "How many portfolios its owner had fixed when the verdict was asked for, this "
                "one included, and the PSR each must therefore reach: whoever fixes several "
                "and keeps the one that passes has chosen among them all."
            ),
        ),
        method=(
            (
                "Corrección de Šidák: con N carteras, cada una debe alcanzar un PSR de "
                "0,95^(1/N), de modo que, si ninguna tiene ventaja y son independientes, la "
                "probabilidad de que no apruebe ninguna sigue siendo 0,95. Cuentan todas las "
                "que fijó, también las que no aprobaron, y el número se toma al pedir el "
                "juicio, así que solo crece. Una cartera sola pide 0,95, como una "
                "estrategia. El historial mínimo se mide a ese PSR."
            ),
            (
                "Šidák's correction: with N portfolios, each must reach a PSR of 0.95^(1/N), "
                "so that, if none has an edge and they are independent, the probability that "
                "none passes is still 0.95. Every one fixed counts, those that failed too, "
                "and the number is taken when the verdict is asked for, so it only grows. A "
                "single portfolio asks 0.95, as a strategy does. The minimum track record is "
                "measured at that PSR."
            ),
        ),
        limits=(
            (
                "Con carteras que comparten estrategias o mercados la corrección es más "
                "estricta de lo necesario. No cuenta las estrategias incubadas solas ni las "
                "carteras solo medidas, que nunca se fijaron. Fijar más carteras endurece "
                "también las que ya estaban: así es como elegir deja de pasar por evidencia."
            ),
            (
                "With portfolios that share strategies or markets the correction is stricter "
                "than needed. It does not count strategies incubated alone or portfolios "
                "only measured, never fixed. Fixing more portfolios also raises the bar for "
                "those already fixed: that is how choosing stops passing for evidence."
            ),
        ),
        references=(_SIDAK, _BAILEY_PSR),
        adrs=(90, 92),
    ),
    MethodNote(
        key="laboratory_fitness",
        area=Area.ROBUSTNESS,
        title=("Puntuación del Laboratorio", "The Laboratory's fitness"),
        definition=(
            (
                "Cómo ordena la búsqueda genética las estrategias que prueba: su Sharpe fuera "
                "de muestra, neto de costes, con penalizaciones. Más alta es mejor; sin Sharpe "
                "fuera de muestra no hay puntuación (vacía, no cero)."
            ),
            (
                "How the genetic search ranks the strategies it tries: their out-of-sample "
                "Sharpe ratio, net of costs, with penalties. Higher is better; without an "
                "out-of-sample Sharpe ratio there is no score (empty, not zero)."
            ),
        ),
        method=(
            (
                "Cada estrategia se opera en un walk-forward sobre la parte de la historia que "
                "ve la búsqueda (el último 20 % queda reservado), con los costes del "
                "mercado. A la media de los Sharpe de prueba se le restan la pérdida fuera de "
                "muestra, operar menos de lo que piden los cortes, la rotación y la "
                "complejidad (cada condición de más). Por generación se publican la mejor "
                "puntuación hasta entonces y la media de la población."
            ),
            (
                "Each strategy is traded in a walk-forward over the part of the history the "
                "search sees (the last 20% is held out), with the market's costs. From the "
                "mean of the test Sharpe ratios the out-of-sample loss, trading less than the "
                "cuts ask for, the turnover and the complexity (each extra condition) are "
                "subtracted. Each generation publishes the best score so far and the mean of "
                "the population."
            ),
        ),
        limits=(
            (
                "Es la medida que la búsqueda maximiza: la mejor puntuación de miles de "
                "pruebas está sesgada hacia arriba por la propia selección. Por eso las "
                "mejores pasan por la puerta de robustez con el número real de pruebas y "
                "por el tramo final."
            ),
            (
                "It is what the search maximises: the best score of thousands of trials is "
                "biased upwards by the selection itself. That is why the best go through the "
                "robustness gate with the real number of trials, and through the holdout."
            ),
        ),
        references=(_BAILEY_DSR, _PARDO),
        adrs=(59, 60),
    ),
    MethodNote(
        key="laboratory_trials",
        area=Area.ROBUSTNESS,
        title=("Pruebas del Laboratorio (N)", "The Laboratory's trials (N)"),
        definition=(
            (
                "Cuántas estrategias distintas probó la búsqueda y cuántas habían probado antes "
                "las búsquedas del mismo mercado: entre todas, la N con que se deflacta el "
                "Sharpe de las candidatas. Las que el backtest rechaza se cuentan aparte y no "
                "son pruebas."
            ),
            (
                "How many distinct strategies the search tried, and how many the earlier "
                "searches of the same market had tried: between them, the N the candidates' "
                "Sharpe ratio is deflated by. Those the backtest refuses are counted apart and "
                "are not trials."
            ),
        ),
        method=(
            (
                "Cada estrategia distinta (por su hash) que se opera cuenta una vez, en todas "
                "las rondas. Se guarda una muestra uniforme de sus retornos (muestreo de "
                "reservorio) para el PBO y la varianza del Sharpe deflactado. Por generación, "
                "la diversidad es el número de estrategias distintas de la población y las "
                "evaluaciones, las puntuadas hasta entonces en la ronda. Cada búsqueda que "
                "termina queda registrada; la siguiente del mismo símbolo (sin espacios y en "
                "mayúsculas) y la misma frecuencia suma sus pruebas a la N, sea cual sea el "
                "preset, la semilla, el lado o el periodo. Un mercado vigilado se busca cada "
                "noche con una semilla nueva, y cada noche es una búsqueda más de su familia."
            ),
            (
                "Each distinct strategy (by its hash) that is traded counts once, across every "
                "round. A uniform sample of their returns (reservoir sampling) is kept for the "
                "PBO and the variance of the deflated Sharpe ratio. Each generation's diversity "
                "is the number of distinct strategies in the population, and its evaluations "
                "those scored so far in the round. Every search that ends is recorded; the "
                "next one of the same symbol (trimmed, in capitals) and frequency adds its "
                "trials to the N, whatever the preset, seed, side or period. A watched market "
                "is searched every night with a new seed, and each night is one more search of "
                "its family."
            ),
        ),
        limits=(
            (
                "No cuenta lo que se probó a mano, fuera del Laboratorio, ni lo que buscó otro "
                "nombre del mismo mercado (BTC-USD y BTC/USDT son dos familias). Dos búsquedas a "
                "la vez no se cuentan entre sí; la siguiente cuenta las dos. La varianza entre "
                "pruebas es la de esta búsqueda: de las anteriores solo se guarda cuántas fueron. "
                "La N de un mercado solo crece: vigilado cada noche, su puerta se endurece noche "
                "tras noche, y no encontrar nada en semanas es una respuesta, no un fallo."
            ),
            (
                "It does not count what was tried by hand, outside the Laboratory, nor what "
                "another name of the same market searched (BTC-USD and BTC/USDT are two "
                "families). Two searches at once do not count each other; the next one counts "
                "both. The variance between trials is this search's: of the earlier ones, only "
                "how many there were is kept. A market's N only grows: watched every night, its "
                "gate grows stricter night after night, and finding nothing for weeks is an "
                "answer, not a failure."
            ),
        ),
        references=(_BAILEY_DSR, _BAILEY_PBO, _WHITE),
        adrs=(53, 60, 76, 77),
    ),
    MethodNote(
        key="laboratory_luck",
        area=Area.ROBUSTNESS,
        title=("La suerte de buscar", "The luck of searching"),
        definition=(
            (
                "El mejor Sharpe por periodo que se espera de N estrategias sin ventaja, tan "
                "dispersas entre sí como las que probó la búsqueda: la vara que una candidata "
                "tiene que superar antes de que su propio Sharpe diga algo. La curva la da para "
                "cada N hasta la de la búsqueda, con las búsquedas anteriores del mercado."
            ),
            (
                "The best per-period Sharpe ratio expected of N strategies without edge, as "
                "far apart as those the search tried: the bar a candidate has to clear before "
                "its own Sharpe ratio says anything. The curve gives it for every N up to the "
                "search's, the market's earlier searches included."
            ),
        ),
        method=(
            (
                "E[máx SR] = √V·[(1 - g)·Z(1 - 1/N) + g·Z(1 - 1/(N·e))], el máximo esperado de "
                "N normales de varianza V (g ≈ 0,5772: la constante de Euler-Mascheroni; Z: la "
                "inversa de la normal). V es la varianza del Sharpe por periodo de las pruebas "
                "de la muestra que tienen uno (las que no operaron no cuentan: un cero sería "
                "inventado). Es el umbral del Sharpe deflactado: cada candidata se compara con "
                "el de las pruebas hechas cuando se juzgó. «Solo esta búsqueda» es la misma "
                "vara con sus pruebas y sin las anteriores."
            ),
            (
                "E[max SR] = √V·[(1 - g)·Z(1 - 1/N) + g·Z(1 - 1/(N·e))], the expected maximum "
                "of N normal draws of variance V (g ≈ 0.5772: the Euler-Mascheroni constant; "
                "Z: the inverse normal). V is the variance of the per-period Sharpe ratio of the "
                "sampled trials that have one (those that never traded are left out: a zero "
                "would be made up). It is the deflated Sharpe ratio's threshold: each "
                "candidate is compared with that of the trials made when it was judged. "
                '"This search alone" is the same bar with its own trials and without the '
                "earlier ones."
            ),
        ),
        limits=(
            (
                "Supone pruebas independientes; las de un algoritmo genético se parecen entre "
                "sí, así que la vara real es algo más baja. La varianza es la de esta búsqueda: "
                "de las anteriores solo se guarda cuántas fueron. Superar la curva no prueba "
                "una ventaja: el Sharpe deflactado corrige además por la asimetría, las colas y "
                "la longitud de la serie, y la puerta pide más que eso. Quedar por debajo dice "
                "que la búsqueda sola explica ese Sharpe."
            ),
            (
                "It assumes independent trials; a genetic algorithm's resemble each other, so "
                "the true bar is somewhat lower. The variance is this search's: of the earlier "
                "ones, only how many there were is kept. Clearing the curve does not prove an "
                "edge: the deflated Sharpe ratio also corrects for skew, tails and the length "
                "of the series, and the gate asks for more than that. Staying below it says "
                "the search alone explains that Sharpe ratio."
            ),
        ),
        references=(_BAILEY_DSR,),
        adrs=(53, 76),
    ),
    MethodNote(
        key="laboratory_frontier",
        area=Area.ROBUSTNESS,
        title=("Frontera de lo probado", "Frontier of what was tried"),
        definition=(
            (
                "Las estrategias que la búsqueda puntuó y que ninguna otra mejora a la vez en "
                "Sharpe fuera de muestra, drawdown máximo y sobreajuste: el compromiso que su "
                "puntuación única resume en un número, enseñado por separado."
            ),
            (
                "The strategies the search scored that no other beats at once on "
                "out-of-sample Sharpe, maximum drawdown and overfitting: the trade-off its "
                "single score sums up in one number, shown apart."
            ),
        ),
        method=(
            (
                "Los objetivos son los de la búsqueda NSGA-II de CryptoWorld: la media del "
                "Sharpe anualizado de los tramos de prueba del walk-forward, el peor drawdown "
                "del backtest sobre la historia buscada y lo que el Sharpe perdió fuera de "
                "muestra. Una estrategia domina a otra si es al menos igual de buena en los "
                "tres y mejor en alguno; la frontera es lo que nada domina, entre todas las "
                "que la búsqueda puntuó. Las que operaron menos del mínimo no entran: con "
                "casi ninguna operación, su drawdown no dice nada."
            ),
            (
                "The objectives are those of CryptoWorld's NSGA-II search: the mean "
                "annualised Sharpe ratio of the walk-forward's test windows, the worst "
                "drawdown of the backtest on the history searched and what the Sharpe ratio "
                "lost out of sample. A strategy dominates another if it is at least as good "
                "on all three and better on one; the frontier is what nothing dominates, among "
                "every strategy the search scored. Those that traded less than the minimum "
                "are left out: with almost no trades, their drawdown says nothing."
            ),
        ),
        limits=(
            (
                "Estar en la frontera no es pasar la puerta: lo dice sobre la historia "
                "buscada, nunca sobre el tramo final, y sin deflactar por las pruebas. Cuantas "
                "más estrategias se prueban, más se acerca la frontera a lo que daría la "
                "suerte. La búsqueda optimiza su puntuación, no estos tres objetivos: la "
                "frontera enseña lo que encontró de paso, no lo mejor que existe."
            ),
            (
                "Being on the frontier is not passing the gate: it speaks of the history "
                "searched, never of the holdout, and without deflating for the trials. The "
                "more strategies are tried, the closer the frontier gets to what luck alone "
                "would give. The search optimises its score, not these three objectives: the "
                "frontier shows what it found on the way, not the best there is."
            ),
        ),
        references=(_DEB,),
        adrs=(59,),
    ),
    MethodNote(
        key="laboratory_book",
        area=Area.ROBUSTNESS,
        title=("Libro de estrategias", "Book of strategies"),
        definition=(
            (
                "Las estrategias robustas de una búsqueda que ganan de formas distintas. Una "
                "robusta cuyos rendimientos se mueven con los de otra mejor es una variante "
                "suya: pasó la misma puerta, pero tenerlas las dos es tener una estrategia "
                "dos veces."
            ),
            (
                "The robust strategies of a search that earn in different ways. A robust "
                "strategy whose returns move with those of a better one is a variant of it: "
                "it passed the same gate, but holding both is holding one strategy twice."
            ),
        ),
        method=(
            (
                "El libro descorrelacionado de CryptoWorld. Se recorren las robustas de mejor "
                "a peor puntuación. Una entra en el libro si la correlación de sus "
                "rendimientos vela a vela en la historia buscada no llega, en valor "
                "absoluto, al umbral (0,7) con ninguna de las que ya están. Si lo alcanza, "
                "queda como variante de la primera con la que choca, con su correlación; el "
                "signo da igual, porque moverse al revés también es la misma fuente. Un par "
                "con menos de 20 velas en común, una serie plana o un valor que falta no se "
                "puede medir: no choca y se cuenta aparte."
            ),
            (
                "CryptoWorld's decorrelated book. The robust strategies are taken from best "
                "score to worst. One joins the book if the correlation of its returns bar by "
                "bar on the history searched stays, in absolute value, below the threshold "
                "(0.7) with every one already in it. If it reaches it, it is kept as a "
                "variant of the first it clashes with, with their correlation; the sign does "
                "not matter, since moving the other way is the same source too. A pair with "
                "fewer than 20 bars in common, a flat series or a missing value cannot be "
                "measured: it does not clash, and it is counted apart."
            ),
        ),
        limits=(
            (
                "Una correlación baja en la historia buscada no garantiza que siga baja: en "
                "una crisis las correlaciones suben juntas. Elegir entre una estrategia y "
                "su variante (por drawdown, por operaciones, por rotación) es decisión del "
                "usuario: el libro se queda con la de mejor puntuación, no con la mejor "
                "para él."
            ),
            (
                "A low correlation on the history searched does not promise it stays low: "
                "in a crisis correlations rise together. Choosing between a strategy and its "
                "variant (by drawdown, by trades, by turnover) is the user's decision: the "
                "book keeps the better score, not the better one for them."
            ),
        ),
        references=(_LOPEZ_MLAM,),
        adrs=(60, 79),
    ),
    MethodNote(
        key="laboratory_book_holdings",
        area=Area.ROBUSTNESS,
        title=("El libro, junto", "The book, held together"),
        definition=(
            (
                "Qué habrían hecho en el tramo final las estrategias del libro con el "
                "capital repartido entre ellas: a partes iguales, la referencia, y por "
                "paridad de riesgo jerárquica (HRP), que da menos capital a la que más oscila "
                "y trata como una sola apuesta a las que se mueven juntas."
            ),
            (
                "What the book's strategies would have done on the holdout with the capital "
                "split between them: in equal parts, the reference, and by hierarchical risk "
                "parity (HRP), which gives less capital to the one that swings more and "
                "treats those that move together as one bet."
            ),
        ),
        method=(
            (
                "Los pesos se deciden solo con la historia buscada: HRP agrupa las "
                "estrategias con enlace simple según la distancia √((1 - correlación)/2) de "
                "sus rendimientos, las ordena por el árbol y reparte el peso por bisección, en "
                "proporción inversa a la varianza de cada mitad, sin invertir la covarianza. "
                "Después se miden en el tramo final, que ni las estrategias ni los pesos "
                "vieron. El capital se reparte una vez, en la primera vela del tramo, y cada "
                "estrategia opera su parte sola, como en cuentas separadas: no se reequilibra "
                "y no hay costes de reequilibrio que suponer. El rendimiento es el del valor "
                "conjunto; el drawdown, la peor caída desde un máximo, contando el capital "
                "inicial. El Sharpe de sus rendimientos vela a vela, anualizado con el "
                "calendario del mercado, va siempre con su intervalo al 95 %, su PSR y su "
                "track record mínimo, como el de un backtest, y con las velas del tramo. "
                "Junto a las dos carteras, lo que hizo cada estrategia sola, medido igual."
            ),
            (
                "The weights are decided on the history searched alone: HRP clusters the "
                "strategies with single linkage by the distance √((1 - correlation)/2) of "
                "their returns, orders them by the tree and splits the weight by bisection, "
                "in inverse "
                "proportion to the variance of each half, without inverting the covariance. "
                "They are then measured on the holdout, which neither the strategies nor the "
                "weights saw. The capital is split once, on the first bar of the holdout, "
                "and each strategy trades its share alone, as in separate accounts: nothing "
                "is rebalanced and no rebalancing cost has to be assumed. The return is that "
                "of the joint value; the drawdown, the worst fall from a peak, counting the "
                "initial capital. The Sharpe ratio of its returns bar by bar, annualised with "
                "the market's calendar, always comes with its 95 % interval, its PSR and its "
                "minimum track record, as a backtest's does, and with the holdout's bars. "
                "Beside the two portfolios, what each strategy did alone, measured the same "
                "way."
            ),
        ),
        limits=(
            (
                "Hace falta un libro de al menos dos estrategias; sin varianza en la "
                "búsqueda no hay riesgo que repartir y HRP no se calcula. Todas operan el "
                "mismo mercado: diversifican entre reglas, no entre activos. El tramo final "
                "es corto y es uno solo: una cartera que gana en él no está validada, y con "
                "pocas velas el Sharpe tiene un intervalo ancho."
            ),
            (
                "It needs a book of at least two strategies; without variance in the search "
                "there is no risk to share out and HRP is not computed. They all trade the "
                "same market: they diversify across rules, not across assets. The holdout "
                "is short and there is only one: a portfolio that earns on it is not "
                "validated, and with few bars the Sharpe ratio has a wide interval."
            ),
        ),
        references=(_LOPEZ_HRP, _BAILEY_PSR),
        adrs=(52, 79),
    ),
    MethodNote(
        key="laboratory_near_miss",
        area=Area.ROBUSTNESS,
        title=("Casi aprobadas", "Near misses"),
        definition=(
            (
                "Las candidatas rechazadas a las que una sola cosa dejó fuera de «robusta», y "
                "por cuánto: su puntuación, un PBO que la recortó o su inestabilidad. No "
                "cambian ningún veredicto: siguen rechazadas."
            ),
            (
                "The rejected candidates that one thing alone kept from robust, and by how "
                "much: their score, a PBO that capped it or their instability. They change "
                "no verdict: they stay rejected."
            ),
        ),
        method=(
            (
                "Cada obstáculo bastaría por sí solo para negar «robusta»: la puntuación de "
                "los controles que pesan por debajo del umbral de la política; un PBO por "
                "encima del 50 %, que la deja por debajo de ese umbral; la inestabilidad "
                "recursiva, que la baja de él. Con uno solo, es casi aprobada; con dos o más, "
                "no hay una causa que señalar. El margen es la distancia dividida por el "
                "umbral (puntos sobre los que pide la política, 76 con la calibrada, o PBO sobre "
                "0,5), lo que hace comparables obstáculos de unidades distintas; se ordenan de "
                "más cerca a más lejos, y la inestabilidad, que es un sí o un no, va al final."
            ),
            (
                "Each obstacle would deny robust by itself: the score of the controls that "
                "weigh below the policy's threshold; a PBO above 50 %, which caps it below "
                "that threshold; recursive instability, which takes it below it. With one "
                "alone it is a near miss; with two or more there is no single cause to point "
                "to. The margin is the distance over the threshold (points over those the policy "
                "asks, 76 with the calibrated one, or PBO over 0.5), which compares obstacles of "
                "different units; they are sorted "
                "closest first, and instability, a yes or a no, goes last."
            ),
        ),
        limits=(
            (
                "No es una invitación a bajar el umbral: elegir la vara después de ver a quién "
                "deja fuera es el sesgo que la puerta existe para frenar, y los umbrales solo "
                "se mueven con la calibración, para todas las búsquedas. Quedarse cerca dice "
                "que quizá merezca otra búsqueda con más historia u otra semilla, no que tenga "
                "ventaja. Una estrategia que lee el futuro no es casi aprobada: está "
                "descalificada. Sin ningún control que pese medido no hay margen que medir."
            ),
            (
                "It is no invitation to lower the threshold: choosing the bar after seeing "
                "whom it leaves out is the bias the gate exists to stop, and the thresholds "
                "only move with the calibration, for every search. Falling short by a hair "
                "says that another search, with more history or another seed, may be worth "
                "it, not that there is an edge. A strategy that reads the future is no near "
                "miss: it is disqualified. With no control that weighs measured, there is no "
                "margin to measure."
            ),
        ),
        adrs=(54, 58, 78),
    ),
    MethodNote(
        key="laboratory_holdout",
        area=Area.ROBUSTNESS,
        title=("Tramo final y clasificación", "Holdout and standing"),
        definition=(
            (
                "Cómo le fue a cada candidata en el último 20 % de la historia, que ni la "
                "búsqueda ni la puerta vieron, y su clasificación: validada (robusta y gana en "
                "el tramo final), candidata (robusta, sin confirmar) o rechazada (no robusta)."
            ),
            (
                "How each candidate did on the last 20% of the history, which neither the "
                "search nor the gate saw, and its standing: validated (robust and it earns on "
                "the holdout), candidate (robust, not confirmed) or rejected (not robust)."
            ),
        ),
        method=(
            (
                "La estrategia, fija, se opera en el tramo final con los costes del mercado y "
                "los indicadores calentados con las velas anteriores. Se publican su Sharpe "
                "anualizado (vacío si no operó), su rentabilidad, su caída máxima y sus "
                "operaciones."
            ),
            (
                "The strategy, fixed, is traded on the holdout with the market's costs and its "
                "indicators warmed on the bars before. Its annualised Sharpe ratio (empty if "
                "it did not trade), its return, its maximum drawdown and its trades are "
                "published."
            ),
        ),
        limits=(
            (
                "Un tramo corto: una validada puede deberse a la suerte de ese tramo, y una "
                "candidata no está refutada. Ninguna es una recomendación de inversión."
            ),
            (
                "A short stretch: a validated strategy may owe it to the luck of that stretch, "
                "and a candidate is not refuted. None of them is investment advice."
            ),
        ),
        references=(_PARDO, _MASTERS),
        adrs=(60,),
    ),
    MethodNote(
        key="strategy_dossier",
        area=Area.ROBUSTNESS,
        title=("Dosier de una estrategia guardada", "A saved strategy's dossier"),
        definition=(
            (
                "Una estrategia que guardó el Laboratorio, operada otra vez en tres tramos de "
                "su mercado: las velas de la búsqueda, que la eligieron; su tramo final, que "
                "no vio al elegirla; y las velas desde que terminó la búsqueda, que no tenía "
                "nadie."
            ),
            (
                "A strategy the Laboratory kept, traded again on three stretches of its "
                "market: the search's bars, which chose it; its holdout, which it did not see "
                "while choosing; and the bars since the search ended, which nobody had."
            ),
        ),
        method=(
            (
                "Las velas se descargan de nuevo desde la primera de la búsqueda. Cada tramo es "
                "un backtest que empieza sin posición en su primera vela, con los costes del "
                "mercado y las velas anteriores como calentamiento de los indicadores. De cada "
                "uno se publican sus velas, operaciones, rentabilidad neta, la de comprar y "
                "mantener, Sharpe anualizado, caída máxima, PSR frente a cero y las velas que "
                "le harían falta para afirmar su ventaja; sin operaciones no hay Sharpe ni PSR. "
                "La curva es un backtest de todas las velas, solo para dibujarla."
            ),
            (
                "The bars are downloaded afresh from the search's first. Each stretch is a "
                "backtest that starts flat on its first bar, with the market's costs and the "
                "bars before as its indicators' warm-up. Each one publishes its bars, trades, "
                "net return, that of buying and holding, annualised Sharpe ratio, maximum "
                "drawdown, PSR against zero and the bars it would take to claim its edge; "
                "without trades there is no Sharpe ratio or PSR. The curve is a backtest of "
                "every bar, only to draw it."
            ),
        ),
        limits=(
            (
                "Las velas de la búsqueda son las más favorables: la eligieron. El tramo "
                "posterior no es una incubación: quien abre el dosier ya eligió qué estrategia "
                "mirar. Ninguna cifra es una recomendación de inversión."
            ),
            (
                "The search's bars are the most flattering: they chose it. The stretch since "
                "is not an incubation: whoever opens the dossier has already chosen which "
                "strategy to look at. No figure is investment advice."
            ),
        ),
        references=(_PARDO, _BAILEY_PSR),
        adrs=(88,),
    ),
    MethodNote(
        key="dossier_reproduced",
        area=Area.ROBUSTNESS,
        title=("Tramo final reproducido", "Holdout reproduced"),
        definition=(
            (
                "Si el tramo final, medido otra vez, da las mismas operaciones, Sharpe y "
                "rentabilidad que guardó el registro cuando se juzgó la estrategia."
            ),
            (
                "Whether the holdout, measured again, gives the same trades, Sharpe ratio and "
                "return the registry kept when the strategy was judged."
            ),
        ),
        method=(
            (
                "Se mide como el Laboratorio: sobre las velas que tenía la búsqueda, operando "
                "desde la primera del tramo final, con los costes del mercado. Las cifras se "
                "comparan sin más margen que el del redondeo de la máquina."
            ),
            (
                "It is measured as the Laboratory does: on the bars the search had, trading "
                "from the first bar of the holdout, with the market's costs. The figures are "
                "compared with no margin beyond the machine's rounding."
            ),
        ),
        limits=(
            (
                "Si no se reproduce, el proveedor revisó sus datos o la búsqueda se lanzó con "
                "otros costes (el registro no los guarda); el dosier no sabe cuál de las dos. "
                "Lo guardado no cambia."
            ),
            (
                "If it does not, the provider revised its data or the search ran with other "
                "costs (the registry does not keep them); the dossier cannot tell which. What "
                "was kept does not change."
            ),
        ),
        adrs=(87, 88),
    ),
    MethodNote(
        key="forward_evidence",
        area=Area.ROBUSTNESS,
        title=("Lo que dicen las velas posteriores", "What the bars since say"),
        definition=(
            (
                "Si las velas desde que terminó la búsqueda confirman su ventaja, la "
                "contradicen o aún no deciden."
            ),
            (
                "Whether the bars since the search ended confirm its edge, contradict it or "
                "cannot decide yet."
            ),
        ),
        method=(
            (
                "El PSR del tramo posterior frente a un Sharpe de cero, con un nivel fijado "
                "antes de mirar: confirmada si llega a 0,95; contradicha si es de 0,05 o menos "
                "(igual de seguro de que no hay ventaja); sin decidir entre medias; sin medir "
                "si no hay velas, no operó o su Sharpe no se puede estimar."
            ),
            (
                "The PSR of the stretch since against a Sharpe ratio of zero, at a level fixed "
                "before looking: confirmed if it reaches 0.95; contradicted if it is 0.05 or "
                "less (as sure that there is no edge); undecided in between; unmeasured "
                "without bars, without trades or without an estimable Sharpe ratio."
            ),
        ),
        limits=(
            (
                "No corrige por haber elegido esta estrategia entre otras para mirarla, y un "
                "tramo corto rara vez decide. Para comprometer capital, la prueba es incubarla "
                "con su política fijada de antemano."
            ),
            (
                "It does not correct for having chosen this strategy among others to look at, "
                "and a short stretch seldom decides. Before committing capital, the test is to "
                "incubate it with its policy fixed in advance."
            ),
        ),
        references=(_BAILEY_PSR,),
        adrs=(74, 88),
    ),
    MethodNote(
        key="champion_portfolio",
        area=Area.ROBUSTNESS,
        title=("Cartera de campeonas", "Champion portfolio"),
        definition=(
            (
                "Estrategias guardadas de varios mercados juntas: lo que hizo cada una y lo "
                "que hicieron en cartera, antes de que pudiera formarse (en muestra) y después "
                "(lo que ninguna búsqueda ni ningún peso vio)."
            ),
            (
                "Saved strategies of several markets held together: what each one did and "
                "what they did as a portfolio, before it could be formed (in sample) and "
                "after (what no search and no weight saw)."
            ),
        ),
        method=(
            (
                "Cada estrategia se mide otra vez con su dosier, sobre velas descargadas de "
                "nuevo y con los costes de su mercado. Su valor se lee una vez por sesión, el "
                "último de cada fecha de sesión, y solo se comparan las sesiones en que "
                "operaron todos los mercados: un festivo es un hueco, y lo que se movió el "
                "otro mercado cae en la siguiente sesión compartida, sin rellenar ni perder "
                "nada. La cartera se forma en la última sesión compartida hasta el fin de la "
                "última búsqueda; los pesos (a partes iguales y por HRP, con al menos 20 "
                "rendimientos), las correlaciones y la diversificación salen de las sesiones "
                "hasta entonces. El capital se reparte una vez al empezar cada ventana y cada "
                "estrategia opera su parte sola, sin reequilibrar: el rendimiento de la "
                "cartera es la suma ponderada del de sus miembros. El Sharpe de los "
                "rendimientos de sesión a sesión se anualiza con las sesiones compartidas por "
                "año y va con su intervalo al 95 %, su PSR y su track record mínimo. Dos "
                "estrategias con |correlación| de 0,7 o más hasta entonces se señalan como la "
                "misma fuente de rendimiento, sin descartar ninguna. La campeona de un "
                "mercado es la mejor validada de su búsqueda más reciente que validó alguna."
            ),
            (
                "Each strategy is measured again with its dossier, on bars downloaded afresh "
                "and with its market's costs. Its value is read once a session, the last of "
                "each session date, and only the sessions on which every market traded are "
                "compared: a holiday is a gap, and what the other market moved falls on the "
                "next shared session, nothing filled and nothing lost. The portfolio is formed "
                "on the last shared session up to the end of the last search; the weights "
                "(in equal parts and by HRP, with at least 20 returns), the correlations and "
                "the diversification come from the sessions up to then. The capital is split "
                "once when each window starts and each strategy trades its share alone, never "
                "rebalanced: the portfolio's return is the weighted sum of its members'. The "
                "Sharpe ratio of the returns from session to session is annualised with the "
                "shared sessions per year and comes with its 95 % interval, its PSR and its "
                "minimum track record. Two strategies with an absolute correlation of 0.7 or "
                "more up to then are flagged as the same source of return, and neither is "
                "dropped. A market's champion is the best validated strategy of its most "
                "recent search that validated one."
            ),
        ),
        limits=(
            (
                "Lo de antes de formarse contiene las velas que eligieron cada estrategia: "
                "es la cifra más halagada. Cada rendimiento está en la divisa de su mercado, "
                "como si estuviera cubierta, y no se modela el coste de reequilibrar: una "
                "cartera real tendrá otras cifras. Con una bolsa entre los miembros, las "
                "criptomonedas se leen en días hábiles. Si las búsquedas terminaron hace "
                "poco, lo de después es corto y rara vez decide. Si sus miembros se cambian "
                "después de ver lo de después, ese tramo ya se ha usado para elegir: es otra "
                "búsqueda, no una prueba; la prueba es incubarla."
            ),
            (
                "What came before it was formed contains the bars that chose each strategy: "
                "it is the most flattered figure. Each return is in its market's currency, as "
                "if the currency were hedged, and rebalancing costs are not modelled: a real "
                "portfolio will have other figures. With a stock market among the members, "
                "crypto markets are read on business days. If the searches ended recently, "
                "what came after is short and seldom decides. If its members are changed after "
                "seeing what came after, that stretch has been used to choose: it is another "
                "search, not a test; the test is incubating it."
            ),
        ),
        references=(_LOPEZ_HRP, _BAILEY_PSR),
        adrs=(79, 88, 89, 91),
    ),
    MethodNote(
        key="portfolio_incubation",
        area=Area.ROBUSTNESS,
        title=("Incubación de una cartera", "Portfolio incubation"),
        definition=(
            (
                "Si una cartera de estrategias fijada antes de ver las velas con las que se la "
                "juzga se ha ganado el dinero real: la misma puerta que una estrategia sola, "
                "sobre el valor de todas juntas, y lo que hizo cada una con su parte."
            ),
            (
                "Whether a portfolio of strategies fixed before the bars it is judged on "
                "existed has earned real money: the same gate as a strategy alone, on the value "
                "of them all together, and what each one did with its share."
            ),
        ),
        method=(
            (
                "El servidor sella el momento en que recibe la cartera: sus miembros, los "
                "costes de cada mercado y la parte del capital de cada uno, que suman uno. "
                "Cada miembro opera su parte solo desde la primera vela de su mercado que "
                "abre después, como en la incubación de una estrategia, sin reequilibrar. Su "
                "valor se lee una vez por sesión, el último de cada fecha de sesión, y la "
                "cartera es la suma de sus valores en las sesiones en que operaron todos los "
                "mercados: un festivo es un hueco y lo que se movió el otro mercado cae en la "
                "siguiente sesión compartida. Sus rendimientos diarios parten del capital, "
                "sus operaciones son las de todos los miembros y se degrada en la primera "
                "sesión compartida en que cae lo que dice la regla. El año tiene las sesiones "
                "del mercado con menos. La misma cartera (mismos miembros y pesos, en "
                "cualquier orden) fijada otra vez es la primera: cambiar costes o capital no "
                "reinicia el reloj."
            ),
            (
                "The server stamps the moment it receives the portfolio: its members, each "
                "market's costs and each one's share of the capital, which add up to one. "
                "Each member trades its share alone from the first bar of its market that "
                "opens after it, as in a strategy's incubation, never rebalanced. Its value is "
                "read once a session, the last of each session date, and the portfolio is the "
                "sum of their values on the sessions on which every market traded: a holiday "
                "is a gap and what the other market moved falls on the next shared session. "
                "Its daily returns start from the capital, its trades are every member's, and "
                "it decays at the first shared session at which it falls as far as the rule "
                "says. A year has the sessions of the market with the fewest. The same "
                "portfolio (same members and weights, in any order) fixed again is the first: "
                "changing costs or capital does not restart the clock."
            ),
        ),
        limits=(
            (
                "Juntar estrategias suaviza la curva: en mundos sin ventaja, una cartera "
                "incuba cerca del 5 % que deja pasar un PSR del 95 %, el doble que una "
                "estrategia sola; por eso el PSR que pide sube con las carteras fijadas "
                "(familia). Cada miembro está en la divisa de su mercado, como si "
                "estuviera cubierta, y los pesos se alejan de los fijados porque no se "
                "reequilibra: una cartera real tendrá otras cifras."
            ),
            (
                "Holding strategies together smooths the curve: on worlds without edge, a "
                "portfolio incubates close to the 5% a 95% PSR lets through, twice as often "
                "as a strategy alone; that is why the PSR it asks rises with the portfolios "
                "fixed (family). Each member is in its market's currency, as if "
                "hedged, and the weights drift from those fixed because nothing is "
                "rebalanced: a real portfolio will have other figures."
            ),
        ),
        references=(_BAILEY_PSR,),
        adrs=(74, 75, 89, 90, 92),
    ),
    MethodNote(
        key="verdict_calibration",
        area=Area.ROBUSTNESS,
        title=("Calibración del veredicto", "Calibration of the verdict"),
        definition=(
            (
                "Cómo se eligieron los pesos y umbrales del veredicto y cuántas veces aprueba: "
                "la tasa de falsos positivos (dice robusta en un mundo nulo, sin ventaja) y la "
                "potencia (dice robusta donde la estrategia tiene un Sharpe verdadero "
                "conocido), por presupuesto, procedimiento y longitud de la historia, cada "
                "tasa con su intervalo de Wilson al 95\u00a0%."
            ),
            (
                "How the verdict's weights and thresholds were chosen and how often it "
                "approves: the false positive rate (it says robust in a null world, without "
                "edge) and the power (it says robust where the strategy has a known true "
                "Sharpe ratio), by budget, procedure and length of history, each rate with "
                "its 95% Wilson interval."
            ),
        ),
        method=(
            (
                "Se graban una vez los diagnósticos de cada prueba de robustez en mundos "
                "SINTÉTICOS hechos desde el bitcoin diario: nulos (paseo aleatorio, bootstrap "
                "estacionario y permutación por bloques) y con memoria, donde cada retorno "
                "arrastra φ veces la media de las 20 velas anteriores (inercia si φ > 0, "
                "reversión si φ < 0) y el Sharpe verdadero de cada estrategia se mide en 16 "
                "trayectorias de 4.000 velas. Con la mitad par de los mundos se recorren los "
                "pesos en pasos del 5\u00a0%; para cada ponderación, el umbral de robusta es "
                "el más bajo cuyo extremo superior de Wilson de falsos positivos no pasa del "
                "5\u00a0% en ningún grupo (presupuesto, procedimiento y longitud). Cada grupo "
                "tiene al menos 150 pruebas nulas por mitad: con menos de 73, ni cero falsos "
                "positivos lo demostrarían. Gana la ponderación que más aprueba con Sharpe "
                "verdadero de 1 o más, con el umbral "
                "tan alto como conserve esa potencia; en empate, la de menos falsas alarmas y "
                "la más cercana a pesos iguales. Frágil es el umbral que maximiza el índice "
                "de Youden por debajo de robusta. Las cifras publicadas son de la otra mitad."
            ),
            (
                "The diagnostics of every robustness test are recorded once on SYNTHETIC "
                "worlds made from daily bitcoin: null ones (random walk, stationary bootstrap "
                "and block permutation) and worlds with memory, where each return carries φ "
                "times the mean of the 20 bars before it (momentum if φ > 0, reversion if "
                "φ < 0) and each strategy's true Sharpe ratio is measured on 16 paths of "
                "4,000 bars. On the even half of the worlds the weights are walked in steps of "
                "5%; for each weighting, the robust threshold is the lowest whose upper Wilson "
                "bound of false positives stays at 5% or below in every group (budget, "
                "procedure and length). Each group has at least 150 null tests per half: "
                "below 73, not even zero false positives would show it. The weighting that "
                "approves most where the true Sharpe ratio is 1 or more wins, with the "
                "threshold as high as keeps that "
                "power; on a tie, the one with fewer false alarms and then the closest to "
                "equal weights. Fragile is the threshold that maximises Youden's index below "
                "robust. The figures published are from the other half."
            ),
        ),
        limits=(
            (
                "Una serie de origen y una forma de ventaja (la memoria de 20 velas): otra "
                "dinámica (saltos, cambios de régimen, colas más gruesas) puede aprobar más o "
                "menos. La potencia depende de la historia: con un año de velas, una ventaja "
                "real y modesta suele quedarse en frágil. El límite se exige al extremo "
                "superior del intervalo de cada tasa, no a la tasa."
            ),
            (
                "One source series and one form of edge (the 20-bar memory): other dynamics "
                "(jumps, regime changes, fatter tails) may approve more or less. The power "
                "depends on the history: with a year of bars, a real and modest edge tends to "
                "stay fragile. The limit is required of the upper end of each rate's "
                "interval, not of the rate."
            ),
        ),
        references=(_POLITIS, _WILSON, _YOUDEN, _BAILEY_AMS),
        adrs=(54, 56, 58),
    ),
    # ── Prediction ──
    MethodNote(
        key="direction_model",
        area=Area.PREDICTION,
        title=("Modelo de dirección", "Direction model"),
        definition=(
            (
                "Si el cierre estará más alto dentro de h velas: un conjunto de modelos "
                "entrenado con las velas anteriores y juzgado solo en las que no vio. Las "
                "filas son las velas con todos sus rasgos y su desenlace conocidos; las "
                "últimas h, cuyo futuro aún no existe, no entran."
            ),
            (
                "Whether the close will be higher in h bars: an ensemble of models trained on "
                "the bars before and judged only on those it did not see. The rows are the "
                "bars with every feature and their outcome known; the last h, whose future "
                "does not exist yet, are left out."
            ),
        ),
        method=(
            (
                "Dieciséis rasgos causales de cada vela, relativos al precio: RSI de 14 y 7, "
                "histograma del MACD, cierre frente a sus medias de 20 y 50 y estas entre sí, "
                "ancho y posición en las bandas de Bollinger, ADX, estocástico %K, "
                "rendimientos de 1, 3 y 10 velas, su desviación, el rango de la vela y el "
                "cambio del volumen (solo si todas las velas lo tienen). Precios ajustados por "
                "dividendos y splits cuando la serie los trae. De tres a seis tramos, tantos "
                "como permitan cuarenta filas cada uno; cada tramo se juzga con un modelo "
                "entrenado en todo lo anterior hasta h velas más un embargo del 1\u00a0% antes "
                "de él: la etiqueta de una fila de entrenamiento no llega al tramo. El "
                "conjunto vota en blando un bosque aleatorio, un boosting por histogramas y "
                "una logística estandarizada, con semilla fija. La llamada sobre la última "
                "vela la hace un modelo final entrenado con todas las filas."
            ),
            (
                "Sixteen causal features of each bar, relative to the price: RSI over 14 and "
                "7, the MACD histogram, the close against its 20- and 50-bar averages and "
                "those against each other, Bollinger's width and position, ADX, stochastic "
                "%K, returns over 1, 3 and 10 bars, their deviation, the bar's range and the "
                "change in volume (only if every bar has one). Prices adjusted for dividends "
                "and splits when the series has them. Three to six stretches, as many as forty "
                "rows each allow; each stretch is judged by a model trained on everything "
                "before it up to h bars plus a 1% embargo: the label of a training row does "
                "not reach the stretch. The ensemble is a soft vote of a random forest, "
                "histogram gradient boosting and a scaled logistic regression, with a fixed "
                "seed. The call on the last bar is made by a final model trained on every "
                "row."
            ),
        ),
        limits=(
            (
                "Fuera de muestra no es en vivo: quien elige el símbolo, la frecuencia y el "
                "horizonte ve toda la historia. Los tramos son pocos y cortos; con unos "
                "cientos de filas, una ventaja de pocos puntos no se distingue del azar. La "
                "medida libre de esa elección es el registro de predicciones."
            ),
            (
                "Out of sample is not live: whoever picks the symbol, the frequency and the "
                "horizon sees the whole history. The stretches are few and short; with a few "
                "hundred rows, an edge of a few points cannot be told from luck. The measure "
                "free of that choice is the prediction record."
            ),
        ),
        references=(_LOPEZ_AFML,),
        adrs=(52, 69),
    ),
    MethodNote(
        key="direction_hit_rate",
        area=Area.PREDICTION,
        title=("Acierto frente a la clase mayoritaria", "Hit rate against the majority class"),
        definition=(
            (
                "La proporción de filas fuera de muestra en que acertó si subía o no, con su "
                "intervalo, frente a decir siempre lo que más ocurrió. Veredicto: «ventaja» si "
                "el extremo inferior del intervalo supera la clase mayoritaria y además bate a "
                "la persistencia; «débil» si acierta más que la mayoritaria sin cumplir las "
                "dos; «sin ventaja» si no."
            ),
            (
                "The share of out-of-sample rows where it called right whether the price rose, "
                "with its interval, against always saying what happened most. Verdict: "
                "«edge» if the lower end of the interval beats the majority class and it also "
                "beats persistence; «weak» if it hits more than the majority class without "
                "both; «no edge» otherwise."
            ),
        ),
        method=(
            (
                "Dice «sube» cuando su probabilidad pasa de la mitad. Acierto = filas "
                "acertadas / filas, con el intervalo de Wilson al 95\u00a0%. La clase "
                "mayoritaria es max(subidas, 1 - subidas), medida en las mismas filas. "
                "Precisión, exhaustividad y F1 son las de «sube»; un empate no es una subida."
            ),
            (
                "It says «up» when its probability is above one half. Hit rate = rows called "
                "right / rows, with the 95% Wilson interval. The majority class is max(rises, "
                "1 - rises), measured on the same rows. Precision, recall and F1 are those of "
                "«up»; a tie is not a rise."
            ),
        ),
        limits=(
            (
                "La clase mayoritaria se conoce después: es generosa con el listón, y por eso "
                "«sin ventaja» es una conclusión firme. El intervalo trata las filas como "
                "independientes; con h > 1 los desenlaces de velas vecinas se solapan y el "
                "intervalo real es más ancho."
            ),
            (
                "The majority class is known after the fact: a generous bar, which is why «no "
                "edge» is a firm conclusion. The interval treats the rows as independent; with "
                "h > 1 the outcomes of neighbouring bars overlap and the real interval is "
                "wider."
            ),
        ),
        references=(_WILSON,),
        adrs=(69,),
    ),
    MethodNote(
        key="direction_persistence",
        area=Area.PREDICTION,
        title=("Frente a la persistencia", "Against persistence"),
        definition=(
            (
                "Si el modelo acierta más que repetir el último movimiento de h velas, en las "
                "mismas filas: el listón ingenuo que un modelo debe batir antes de llamarse "
                "ventaja."
            ),
            (
                "Whether the model hits more than repeating the last h-bar move, on the same "
                "rows: the naive bar a model must beat before it is called an edge."
            ),
        ),
        method=(
            (
                "Prueba pareada de McNemar, exacta y de una cola: solo cuentan las filas en "
                "que uno acierta y el otro no. p = probabilidad de que el modelo gane tantas "
                "de esas filas o más si los dos fueran iguales (binomial con p = ½). Bate a la "
                "persistencia si p < 0,05."
            ),
            (
                "McNemar's paired test, exact and one-sided: only the rows where one is right "
                "and the other wrong count. p = probability of the model winning that many of "
                "those rows or more if both were equal (binomial with p = ½). It beats "
                "persistence if p < 0.05."
            ),
        ),
        limits=(
            (
                "Comparar los dos intervalos desperdicia casi todo: las filas en que ambos "
                "aciertan o fallan no dicen nada. Una sola comparación; elegir entre muchos "
                "modelos el que bate a la persistencia exige corregir por todos."
            ),
            (
                "Comparing the two intervals wastes nearly everything: the rows both get right "
                "or wrong say nothing. One comparison; picking among many models the one that "
                "beats persistence requires correcting for all of them."
            ),
        ),
        references=(_MCNEMAR, _DIETTERICH),
        adrs=(69,),
    ),
    MethodNote(
        key="direction_calibration",
        area=Area.PREDICTION,
        title=("Calibración de la probabilidad", "Calibration of the probability"),
        definition=(
            (
                "Si su probabilidad de subida se puede leer como tal: cuando dice 60\u00a0%, "
                "¿sube seis de cada diez veces? El AUC dice si ordena bien (0,5 es no "
                "ordenar); el Brier, cuánto se equivoca en cuadrado (0,25 es una moneda)."
            ),
            (
                "Whether its probability of a rise can be read as one: when it says 60%, does "
                "it rise six times in ten? The AUC says whether it ranks well (0.5 is no "
                "ranking); the Brier score, how wrong it is squared (0.25 is a coin)."
            ),
        ),
        method=(
            (
                "Platt: una logística de la probabilidad del conjunto aprendida de todas sus "
                "respuestas fuera de muestra, sin reentrenar nada; es la probabilidad que se "
                "publica. El Brier se mide con un Platt aprendido en la primera mitad y "
                "evaluado en la segunda («anidado»); con mitades de menos de veinte filas o de "
                "un solo desenlace, sobre lo que aprendió, y se dice. AUC = probabilidad de "
                "que una subida reciba más probabilidad que una bajada (por rangos)."
            ),
            (
                "Platt: a logistic of the ensemble's probability learnt from all its "
                "out-of-sample answers, re-training nothing; it is the probability published. "
                "The Brier score uses a Platt learnt on the first half and scored on the "
                "second («nested»); with halves under twenty rows or of one outcome, on what it "
                "learnt from, and it says so. AUC = probability that a rise gets a higher "
                "probability than a fall (by ranks)."
            ),
        ),
        limits=(
            (
                "La probabilidad publicada se calibró con las mismas respuestas que la juzgan; "
                "solo el Brier anidado está libre de eso. Una probabilidad bien calibrada "
                "cerca de la mitad no es una ventaja."
            ),
            (
                "The probability published was calibrated on the answers that judge it; only "
                "the nested Brier score is free of that. A well-calibrated probability near "
                "one half is no edge."
            ),
        ),
        references=(_PLATT,),
        adrs=(69,),
    ),
    MethodNote(
        key="conformal_sets",
        area=Area.PREDICTION,
        title=("Conjuntos conformales", "Conformal sets"),
        definition=(
            (
                "En vez de una dirección, el conjunto de direcciones que no puede descartar "
                "con un error alfa: «sube», «baja», las dos (no sabe distinguirlas) o ninguna (la "
                "vela no se parece a nada de lo calibrado). Garantiza que el desenlace está en "
                "el conjunto al menos 1 - alfa de las veces, si el futuro se parece al pasado."
            ),
            (
                "Instead of a direction, the set of directions it cannot rule out at an error "
                "alpha: «up», «down», both (it cannot tell them apart) or none (the bar is unlike "
                "anything calibrated on). It guarantees the outcome is in the set at least "
                "1 - alpha of the time, if the future resembles the past."
            ),
        ),
        method=(
            (
                "El umbral se calibra con la primera mitad de las respuestas fuera de muestra "
                "(al menos 30): la no conformidad de cada una es 1 - la probabilidad que dio "
                "a lo que pasó, y el umbral es la ⌈(n + 1)(1 - alfa)⌉-ésima más pequeña. Una "
                "dirección entra si su probabilidad llega a 1 - umbral. La cobertura se mide "
                "en la segunda mitad, con el umbral fijo, y otra vez con el nivel adaptativo "
                "de Gibbs y Candès (gamma = 0,01), que lo corrige tras cada desenlace. Sin umbral, "
                "la llamada es neutral en la banda de ±5 puntos alrededor de la mitad."
            ),
            (
                "The threshold is calibrated on the first half of the out-of-sample answers "
                "(30 at least): the nonconformity of each is 1 - the probability it gave to "
                "what happened, and the threshold is the ⌈(n + 1)(1 - alpha)⌉-th smallest. A "
                "direction enters if its probability reaches 1 - threshold. The coverage is "
                "measured on the second half, with the threshold fixed, and again with Gibbs "
                "and Candès' adaptive level (gamma = 0.01), which corrects it after each outcome. "
                "Without a threshold, the call is neutral within ±5 points of one half."
            ),
        ),
        limits=(
            (
                "La garantía supone observaciones intercambiables, que una serie de precios no "
                "cumple: por eso se mide la cobertura en datos que no calibraron. Un conjunto "
                "con las dos direcciones cubre siempre y no dice nada: su utilidad es el "
                "tamaño medio."
            ),
            (
                "The guarantee assumes exchangeable observations, which a price series is "
                "not: that is why the coverage is measured on data that did not calibrate. A "
                "set with both directions always covers and says nothing: its usefulness is "
                "the mean size."
            ),
        ),
        references=(_ANGELOPOULOS, _GIBBS),
        adrs=(67, 69),
    ),
    MethodNote(
        key="live_hit_rate",
        area=Area.PREDICTION,
        title=("Acierto en vivo frente a lo prometido", "Live hit rate against its promise"),
        definition=(
            (
                "Cuántas de las llamadas «sube» o «baja» que el modelo hizo sobre la última "
                "vela, antes de conocer el desenlace, acertaron, frente al acierto fuera de "
                "muestra que cada una prometía. Deriva: «vigilar» si acierta menos de lo "
                "prometido más allá del azar al 5\u00a0%, «deriva» al 1\u00a0%, «sin datos» con "
                "menos de diez llamadas independientes resueltas."
            ),
            (
                "How many of the «up» or «down» calls the model made on the latest bar, "
                "before the outcome was known, were right, against the out-of-sample hit rate "
                "each promised. Drift: «watch» if it hits less than promised beyond chance at "
                "5%, «drift» at 1%, «insufficient» with fewer than ten independent calls "
                "resolved."
            ),
        ),
        method=(
            (
                "Cada llamada se resuelve en la vela que está exactamente h velas después, con "
                "los dos cierres de la misma serie descargada de nuevo; si esa vela falta es un "
                "hueco, nunca la siguiente. Solo cuentan las llamadas cuyos tramos [vela, vela "
                "+ h] no se solapan dentro de su serie (voraz en el tiempo): dos llamadas "
                "seguidas comparten casi todo su desenlace. p = probabilidad de tan pocos "
                "aciertos o menos si cada llamada acertara con lo que prometió "
                "(Poisson-binomial exacta, de una cola); el acierto, con su intervalo de "
                "Wilson al 95\u00a0%. Se reparte por el veredicto que tenía el modelo al "
                "llamar, por símbolo y en ocho tramos de llamadas consecutivas."
            ),
            (
                "Each call is resolved on the bar exactly h bars later, with both closes from "
                "the same series downloaded afresh; if that bar is missing it is a gap, never "
                "the next one. Only the calls whose spans [bar, bar + h] do not overlap within "
                "their series count (greedy in time): two calls in a row share most of their "
                "outcome. p = probability of so few hits or fewer if each call hit as often as "
                "it promised (exact Poisson binomial, one-sided); the hit rate, with its 95% "
                "Wilson interval. It is split by the verdict the model had when it called, by "
                "symbol and into eight stretches of consecutive calls."
            ),
        ),
        limits=(
            (
                "Es la única medida libre de elegir el modelo después de ver los datos, pero "
                "necesita tiempo: con pocas decenas de llamadas solo detecta caídas grandes. "
                "Mide si el modelo cumple lo que prometió, no si gana dinero; las llamadas "
                "neutrales no cuentan."
            ),
            (
                "It is the only measure free of picking the model after seeing the data, but "
                "it takes time: with a few dozen calls it only detects large falls. It "
                "measures whether the model keeps its promise, not whether it makes money; "
                "neutral calls do not count."
            ),
        ),
        references=(_WILSON, _LOPEZ_AFML),
        adrs=(70, 71),
    ),
    MethodNote(
        key="live_skill",
        area=Area.PREDICTION,
        title=("Habilidad de las probabilidades", "Skill of the probabilities"),
        definition=(
            (
                "Si las probabilidades de las llamadas en vivo se equivocan menos que la tasa "
                "de subidas que su mercado había mostrado hasta entonces: el Brier de las dos, "
                "la parte de su error que quita el modelo y si la diferencia va más allá del "
                "azar."
            ),
            (
                "Whether the probabilities of the live calls are less wrong than the rate of "
                "rises their market had shown until then: the Brier score of both, the share "
                "of its error the model removes and whether the difference is beyond chance."
            ),
        ),
        method=(
            (
                "Sobre las llamadas resueltas que no se solapan en su serie, abstenciones "
                "incluidas (también tienen probabilidad). El Brier es la media de (p - y)², "
                "con y = 1 si la vela subió. La referencia de cada llamada es la regla de "
                "sucesión de Laplace sobre las anteriores de su mercado, (subidas + 1) / "
                "(vistas + 2): solo sabe lo que ya se sabía al llamar. La habilidad es "
                "1 - Brier / referencia. La prueba es la de Diebold y Mariano sobre la "
                "diferencia de pérdidas, con la t de Student de Harvey, Leybourne y Newbold, "
                "de una cola: como las llamadas no se solapan, no hace falta corregir la "
                "autocorrelación."
            ),
            (
                "On the resolved calls that do not overlap within their series, abstentions "
                "included (they have a probability too). The Brier score is the mean of "
                "(p - y)², with y = 1 if the bar rose. Each call's reference is Laplace's rule "
                "of succession on the earlier ones of its market, (rises + 1) / (seen + 2): it "
                "knows only what was known when the call was made. The skill is 1 - Brier / "
                "reference. The test is Diebold and Mariano's on the loss difference, with "
                "Harvey, Leybourne and Newbold's Student-t, one-sided: since the calls do not "
                "overlap, no correction for autocorrelation is needed."
            ),
        ),
        limits=(
            (
                "Un modelo puede acertar más de la mitad y no tener habilidad: si el mercado "
                "sube casi siempre, la tasa base también acierta. La referencia empieza en "
                "una moneda y aprende; con pocas llamadas, la prueba tiene poca potencia. No "
                "dice nada de lo que se gana: eso es seguir las llamadas."
            ),
            (
                "A model can be right more than half the time and have no skill: if the market "
                "nearly always rises, the base rate is right too. The reference starts at a "
                "coin and learns; with few calls, the test has little power. It says nothing "
                "of what is earned: that is following the calls."
            ),
        ),
        references=(_BRIER, _GNEITING, _DIEBOLD, _HARVEY),
        adrs=(70, 93),
    ),
    MethodNote(
        key="live_reliability",
        area=Area.PREDICTION,
        title=("Fiabilidad de las probabilidades", "Reliability of the probabilities"),
        definition=(
            (
                "Para cada tramo de probabilidad de subida, cuántas llamadas cayeron en él, "
                "su probabilidad media y cuántas veces subió de verdad la vela: un 70 % bien "
                "calibrado sube siete de cada diez."
            ),
            (
                "For each band of the probability of a rise, how many calls fell in it, their "
                "mean probability and how often the bar actually rose: a well-calibrated 70% "
                "rises seven times in ten."
            ),
        ),
        method=(
            (
                "Las mismas llamadas que la habilidad, en cinco tramos de una quinta parte "
                "(el último incluye el 1). La frecuencia lleva su intervalo de Wilson al 95 %; "
                "los tramos vacíos no se publican."
            ),
            (
                "The same calls as the skill, in five bands of a fifth (the last includes 1). "
                "The frequency carries its Wilson 95% interval; empty bands are not "
                "published."
            ),
        ),
        limits=(
            (
                "Con pocas llamadas por tramo, los intervalos son anchos: que la probabilidad "
                "media caiga dentro no prueba que esté calibrada, solo que no se puede decir "
                "lo contrario."
            ),
            (
                "With few calls per band, the intervals are wide: a mean probability inside "
                "one does not prove calibration, only that the opposite cannot be said."
            ),
        ),
        references=(_WILSON, _GNEITING),
        adrs=(70, 93),
    ),
    MethodNote(
        key="live_follow",
        area=Area.PREDICTION,
        title=("Seguir las llamadas", "Following the calls"),
        definition=(
            (
                "Lo que habría rendido cada llamada decidida si se hubiera seguido, comprando "
                "en «sube» y vendiendo en corto en «baja», frente a mantener comprado en los "
                "mismos tramos, y el coste por operación al que seguirlas deja de rendir."
            ),
            (
                "What each decided call would have returned had it been followed, buying on "
                '"up" and selling short on "down", against holding long over the same '
                "spans, and the cost per trade at which following them stops paying."
            ),
        ),
        method=(
            (
                "Sobre las llamadas decididas que no se solapan, el rendimiento de cada una es "
                "el cambio del cierre de la vela llamada al de la vela a la que se refiere, "
                "con su signo si dijo «baja». Se publica su media por llamada con su t de "
                "Student frente a cero, la media de mantener comprado y la diferencia, con una "
                "t pareada, ambas de una cola. El coste de equilibrio es la media bruta: con "
                "un coste por llamada (ida y vuelta) igual o mayor, seguirlas no rinde."
            ),
            (
                "On the decided calls that do not overlap, each one's return is the change "
                "from the close of the bar called to that of the bar it is about, with its "
                'sign if it said "down". Its mean per call is published with its Student-t '
                "against zero, the mean of holding long and the difference, with a paired t, "
                "both one-sided. The break-even cost is the gross mean: with a cost per call "
                "(round trip) equal or higher, following them does not pay."
            ),
        ),
        limits=(
            (
                "Bruto: sin comisiones, deslizamiento, préstamo del corto ni financiación, "
                "que son del mercado y no del modelo; el coste de equilibrio dice cuánto "
                "aguanta. Cada llamada pesa lo mismo, sin dimensionar por convicción, y "
                "seguir solo las que no se solapan deja fuera las demás."
            ),
            (
                "Gross: without commissions, slippage, short borrowing or funding, which are "
                "the market's, not the model's; the break-even cost says how much it can "
                "bear. Every call weighs the same, with no conviction sizing, and following "
                "only those that do not overlap leaves the rest out."
            ),
        ),
        adrs=(70, 93),
    ),
    MethodNote(
        key="live_coverage",
        area=Area.PREDICTION,
        title=("Cobertura conformal en vivo", "Live conformal coverage"),
        definition=(
            (
                "Cuántas veces el desenlace estuvo en el conjunto conformal de la llamada, "
                "frente al 1 - alfa que garantizaba. Si cubre menos más allá del azar al "
                "5\u00a0%, el pasado con que se calibró ya no se parece al presente."
            ),
            (
                "How often the outcome was in the call's conformal set, against the "
                "1 - alpha it guaranteed. If it covers less beyond chance at 5%, the past it "
                "was calibrated on no longer resembles the present."
            ),
        ),
        method=(
            (
                "Las llamadas resueltas con conjunto conformal cuyos tramos no se solapan, "
                "como en el acierto en vivo. p = probabilidad de tan pocas coberturas o menos "
                "si cada una cubriera con 1 - alfa (Poisson-binomial exacta, de una cola)."
            ),
            (
                "The resolved calls with a conformal set whose spans do not overlap, as in "
                "the live hit rate. p = probability of so few covered or fewer if each covered "
                "with 1 - alpha (exact Poisson binomial, one-sided)."
            ),
        ),
        limits=(
            (
                "Un conjunto con las dos direcciones cubre siempre: una cobertura alta no es "
                "utilidad. Con alfa pequeño hacen falta muchas llamadas para ver un fallo."
            ),
            (
                "A set with both directions always covers: a high coverage is not "
                "usefulness. With a small alpha it takes many calls to see a failure."
            ),
        ),
        references=(_ANGELOPOULOS, _GIBBS),
        adrs=(67, 70, 71),
    ),
    MethodNote(
        key="feature_importance",
        area=Area.PREDICTION,
        title=("Importancia de los rasgos", "Feature importance"),
        definition=(
            (
                "Cuánto acierto fuera de muestra debe el modelo a cada grupo de rasgos "
                "parecidos, y qué rasgos empujaron más su última llamada."
            ),
            (
                "How much out-of-sample accuracy the model owes each group of similar "
                "features, and which features pushed its last call most."
            ),
        ),
        method=(
            (
                "Los rasgos que correlan 0,7 o más (en cadena) forman un grupo. En cada tramo "
                "de diez filas o más se baraja cada grupo entero y se mide el acierto perdido; "
                "la importancia es la media entre tramos, con su error estándar y un p-valor "
                "de una cola (t de Student), corregidos por Benjamini-Hochberg al 10\u00a0%. "
                "Impulsores: la probabilidad de subida del bosque menos la que da con cada "
                "rasgo en su mediana de entrenamiento, uno a uno; los seis mayores."
            ),
            (
                "Features that correlate at 0.7 or more (in a chain) form a group. On each "
                "stretch of ten rows or more each whole group is shuffled and the accuracy "
                "lost is measured; the importance is the mean across stretches, with its "
                "standard error and a one-sided p-value (Student's t), corrected by "
                "Benjamini-Hochberg at 10%. Drivers: the forest's probability of a rise less "
                "the one with each feature at its training median, one at a time; the six "
                "largest."
            ),
        ),
        limits=(
            (
                "Una importancia es de este modelo, no del mercado; si el modelo no tiene "
                "ventaja, su importancia es ruido. Los impulsores no son SHAP: mueven un rasgo "
                "cada vez y no reparten las interacciones."
            ),
            (
                "An importance belongs to this model, not to the market; if the model has no "
                "edge, its importance is noise. The drivers are not SHAP: they move one "
                "feature at a time and do not share out the interactions."
            ),
        ),
        references=(_LOPEZ_AFML, _LOPEZ_MLAM, _BENJAMINI),
        adrs=(68, 69),
    ),
    # ── Simulation ──
    MethodNote(
        key="monte_carlo",
        area=Area.SIMULATION,
        title=("Simulación de Monte Carlo", "Monte Carlo simulation"),
        definition=(
            (
                "Miles de trayectorias posibles del valor para ver el abanico de resultados en "
                "el horizonte: sus percentiles, el valor final esperado y mediano, la "
                "probabilidad de acabar perdiendo y los parámetros que usó."
            ),
            (
                "Thousands of possible paths of the value to see the range of outcomes at the "
                "horizon: their percentiles, the expected and median final value, the chance "
                "of ending with a loss and the parameters it used."
            ),
        ),
        method=(
            (
                "Se calibra con los log-retornos por periodo: deriva histórica, nula, el tipo "
                "libre de riesgo o supuesta; volatilidad histórica o supuesta. Choques normales "
                "(GBM multivariante por Cholesky), t de Student multivariante (colas gruesas) o "
                "bootstrap estacionario de periodos históricos. La política de rebalanceo se "
                "aplica dentro de cada trayectoria; con semilla, es reproducible."
            ),
            (
                "Calibrated on log returns per period: historical, zero, risk-free or assumed "
                "drift; historical or assumed volatility. Gaussian shocks (multivariate GBM by "
                "Cholesky), multivariate Student's t (fat tails) or a stationary bootstrap of "
                "historical periods. The rebalancing policy runs inside every path; with a "
                "seed, it is reproducible."
            ),
        ),
        limits=(
            (
                "Proyecta los supuestos, no el futuro: con parámetros históricos repite el "
                "pasado. El modelo normal subestima los extremos."
            ),
            (
                "It projects the assumptions, not the future: with historical parameters it "
                "repeats the past. The Gaussian model understates the extremes."
            ),
        ),
        references=(_GLASSERMAN, _POLITIS),
        adrs=(16, 19),
    ),
    MethodNote(
        key="simulated_risk",
        area=Area.SIMULATION,
        title=("Riesgo simulado", "Simulated risk"),
        definition=(
            (
                "El VaR, el CVaR y la máxima caída sobre todo el horizonte simulado, como "
                "fracción del valor inicial; el VaR y el CVaR, con su intervalo de confianza."
            ),
            (
                "The VaR, the CVaR and the maximum drawdown over the whole simulated horizon, "
                "as a fraction of the initial value; the VaR and the CVaR with their "
                "confidence interval."
            ),
        ),
        method=(
            (
                "Cuantiles de la pérdida final y de la máxima caída de las trayectorias. El "
                "intervalo y el error estándar miden el error de simular un número finito de "
                "trayectorias."
            ),
            (
                "Quantiles of the final loss and of the maximum drawdown of the paths. The "
                "interval and the standard error measure the error of simulating a finite "
                "number of paths."
            ),
        ),
        limits=(
            (
                "El intervalo mide el error de simular, no el del modelo: más trayectorias lo "
                "estrechan sin hacer el modelo más cierto."
            ),
            (
                "The interval measures the error of simulating, not that of the model: more "
                "paths narrow it without making the model truer."
            ),
        ),
        references=(_GLASSERMAN,),
        adrs=(16,),
    ),
    MethodNote(
        key="planning",
        area=Area.SIMULATION,
        title=("Plan de ahorro", "Savings plan"),
        definition=(
            (
                "Las probabilidades de un plan con aportaciones mensuales, en dinero de hoy: "
                "alcanzar el objetivo, quedarse sin dinero, la riqueza final mediana, lo que "
                "falta de media cuando no se alcanza y la aportación que lo alcanza con la "
                "probabilidad pedida."
            ),
            (
                "The odds of a plan with monthly contributions, in today's money: reaching "
                "the goal, running out of money, the median final wealth, the average gap "
                "when the goal is missed and the contribution that reaches it with the "
                "probability asked."
            ),
        ),
        method=(
            (
                "El activo o la cartera se simula mes a mes, calibrado sobre su propio valor, y "
                "cada trayectoria compone los flujos: W_t = max(W_(t-1)·(1 + R_t) + c_t, 0). Se "
                "deflacta con la inflación supuesta. Como la riqueza final es lineal en la "
                "aportación, la necesaria se calcula exactamente sobre las mismas trayectorias."
            ),
            (
                "The asset or portfolio is simulated month by month, calibrated on its own "
                "value, and every path compounds the cash flows: W_t = max(W_(t-1)·(1 + R_t) + "
                "c_t, 0). It is deflated by the assumed inflation. As the final wealth is "
                "linear in the contribution, the one needed is computed exactly on the same "
                "paths."
            ),
        ),
        limits=(
            (
                "Hereda los supuestos del Monte Carlo; la inflación es un supuesto fijo y no "
                "hay impuestos."
            ),
            (
                "It inherits the Monte Carlo's assumptions; inflation is a fixed assumption "
                "and there are no taxes."
            ),
        ),
        adrs=(24,),
    ),
    # ── Portfolios ──
    MethodNote(
        key="optimization",
        area=Area.PORTFOLIO,
        title=("Optimización de carteras", "Portfolio optimisation"),
        definition=(
            (
                "Los pesos que minimizan el riesgo, maximizan el Sharpe, buscan una "
                "rentabilidad objetivo o reparten el riesgo, con su rentabilidad, volatilidad "
                "y Sharpe esperados y la frontera eficiente."
            ),
            (
                "The weights that minimise risk, maximise the Sharpe ratio, seek a target "
                "return or spread the risk, with their expected return, volatility and Sharpe "
                "ratio and the efficient frontier."
            ),
        ),
        method=(
            (
                "Media-varianza de Markowitz con límites por activo, sobre la media y la "
                "covarianza de los retornos históricos; también paridad de riesgo, inversa de "
                "la volatilidad, HRP y Black-Litterman. Las cifras son ex ante: lo que esperan "
                "esas estimaciones."
            ),
            (
                "Markowitz mean-variance with bounds per asset, on the mean and covariance of "
                "the historical returns; also risk parity, inverse volatility, HRP and "
                "Black-Litterman. The figures are ex ante: what those estimates expect."
            ),
        ),
        limits=(
            (
                "Muy sensible al error de la media estimada, que tiende a maximizar. No es una "
                "previsión: es la mejor cartera si el pasado se repitiera."
            ),
            (
                "Very sensitive to the error of the estimated mean, which it tends to "
                "maximise. It is not a forecast: it is the best portfolio if the past repeated "
                "itself."
            ),
        ),
        references=(_MARKOWITZ, _BLACK, _LOPEZ_HRP, _MAILLARD),
        adrs=(23,),
    ),
    MethodNote(
        key="covariance",
        area=Area.PORTFOLIO,
        title=("Covarianza y contracción", "Covariance and shrinkage"),
        definition=(
            (
                "Cómo se mueven juntos los activos, y cuánto se contrajo su estimación hacia "
                "una matriz más estable (0: la muestral; 1: la identidad escalada)."
            ),
            (
                "How the assets move together, and how far its estimate was shrunk towards a "
                "steadier matrix (0: the sample one; 1: the scaled identity)."
            ),
        ),
        method=(
            (
                "Covarianza muestral por pares completos, reparada para ser semidefinida "
                "positiva, o Ledoit-Wolf hacia la varianza media por la identidad con la "
                "intensidad óptima, que conserva la varianza total."
            ),
            (
                "Pairwise-complete sample covariance, repaired to be positive semidefinite, or "
                "Ledoit-Wolf towards the average variance times the identity with the optimal "
                "intensity, which keeps the total variance."
            ),
        ),
        limits=(
            (
                "Con pocas observaciones por activo cualquier estimación es ruidosa: la "
                "contracción reduce el error, no lo elimina."
            ),
            (
                "With few observations per asset any estimate is noisy: shrinkage reduces the "
                "error, it does not remove it."
            ),
        ),
        references=(_LEDOIT,),
        adrs=(16, 23),
    ),
    MethodNote(
        key="risk_contributions",
        area=Area.PORTFOLIO,
        title=("Contribución al riesgo", "Risk contributions"),
        definition=(
            (
                "Qué parte de la volatilidad de la cartera aporta cada activo: su volatilidad "
                "marginal, su contribución y su proporción del total (suman 1)."
            ),
            (
                "Which part of the portfolio's volatility each holding brings: its marginal "
                "volatility, its contribution and its share of the total (they add up to 1)."
            ),
        ),
        method=(
            (
                "Descomposición de Euler: el peso por la volatilidad marginal, (C·w)_i entre la "
                "volatilidad de la cartera con C la covarianza; las contribuciones suman la "
                "volatilidad de la cartera."
            ),
            (
                "Euler decomposition: the weight times the marginal volatility, (C·w)_i over "
                "the portfolio volatility with C the covariance; the contributions add up to "
                "the portfolio volatility."
            ),
        ),
        limits=(
            (
                "Usa la covarianza estimada y hereda su error; en una crisis las correlaciones "
                "cambian."
            ),
            (
                "It uses the estimated covariance and inherits its error; in a crisis the "
                "correlations change."
            ),
        ),
        references=(_MAILLARD,),
        adrs=(13,),
    ),
    MethodNote(
        key="effective_assets",
        area=Area.PORTFOLIO,
        title=("Número efectivo de activos", "Effective number of assets"),
        definition=(
            (
                "Cuántos activos con el mismo peso darían la misma concentración: 1 si todo "
                "está en uno, N si se reparte por igual entre N."
            ),
            (
                "How many equally weighted assets would give the same concentration: 1 if "
                "everything is in one, N if it is spread evenly across N."
            ),
        ),
        method=(
            "La inversa del índice de Herfindahl de los pesos: 1 / suma(w_i^2).",
            "The inverse of the Herfindahl index of the weights: 1 / sum(w_i^2).",
        ),
        limits=(
            (
                "Mira los pesos, no las correlaciones: diez activos que se mueven igual "
                "cuentan como diez."
            ),
            (
                "It looks at the weights, not the correlations: ten assets that move alike "
                "count as ten."
            ),
        ),
        adrs=(13,),
    ),
    MethodNote(
        key="diversification_ratio",
        area=Area.PORTFOLIO,
        title=("Ratio de diversificación", "Diversification ratio"),
        definition=(
            (
                "Cuánto se compensan entre sí las piezas de una cartera: la volatilidad que "
                "tendría si todas se movieran a la vez, sobre la que tiene. 1 si se mueven "
                "como una sola; más cuanto más se compensan."
            ),
            (
                "How much the pieces of a portfolio offset each other: the volatility it "
                "would have if they all moved together, over the one it has. 1 if they move "
                "as one; higher the more they offset."
            ),
        ),
        method=(
            (
                "suma(w_i · vol_i) / raíz(w' Σ w), con los pesos w, la volatilidad de cada "
                "pieza y su covarianza Σ, estimadas en la misma historia con la que se "
                "decidieron los pesos. Completa al número efectivo, que solo mira los pesos: "
                "dos piezas a partes iguales que se mueven igual son dos en el número "
                "efectivo y 1 en este ratio."
            ),
            (
                "sum(w_i · vol_i) / sqrt(w' Σ w), with the weights w, each piece's volatility "
                "and their covariance Σ, estimated on the same history the weights were "
                "decided on. It complements the effective number, which looks at the weights "
                "alone: two pieces in equal parts that move alike are two by the effective "
                "number and 1 by this ratio."
            ),
        ),
        limits=(
            (
                "Es una estimación sobre el pasado: en una crisis las correlaciones suben "
                "juntas y el ratio cae hacia 1 justo cuando más falta hace. Sin volatilidad "
                "no se define."
            ),
            (
                "It is an estimate on the past: in a crisis correlations rise together and "
                "the ratio falls towards 1 just when it is needed most. Without volatility "
                "it is not defined."
            ),
        ),
        references=(_CHOUEIFATY,),
        adrs=(79,),
    ),
    # ── Market ──
    MethodNote(
        key="order_flow",
        area=Area.MARKET,
        title=("Flujo de órdenes", "Order flow"),
        definition=(
            (
                "Quién empujó el precio en cada vela: el delta (compra agresiva menos venta "
                "agresiva), su suma acumulada (CVD), la proporción de compra y el precio medio "
                "ponderado por volumen (VWAP)."
            ),
            (
                "Who pushed the price in each bar: the delta (aggressive buying minus "
                "aggressive selling), its running sum (CVD), the buy ratio and the "
                "volume-weighted average price (VWAP)."
            ),
        ),
        method=(
            (
                "Con el lado agresor que publica el exchange para cada vela: delta = volumen "
                "comprador - vendedor; CVD, su suma acumulada; proporción de compra = volumen "
                "comprador / total; VWAP = volumen en la divisa de cotización / volumen en el "
                "activo."
            ),
            (
                "With the aggressor side the exchange publishes for each bar: delta = buy "
                "volume - sell volume; CVD, its running sum; buy ratio = buy volume / total; "
                "VWAP = quote volume / base volume."
            ),
        ),
        limits=(
            (
                "Es el flujo de un exchange, no el de todo el mercado; sin volumen en la vela, "
                "la proporción y el VWAP no están definidos."
            ),
            (
                "It is one exchange's flow, not the whole market's; without volume in the bar, "
                "the ratio and the VWAP are undefined."
            ),
        ),
        adrs=(31,),
    ),
    MethodNote(
        key="funding",
        area=Area.MARKET,
        title=("Funding de los perpetuos", "Perpetual funding"),
        definition=(
            (
                "Lo que se pagan largos y cortos de un perpetuo en cada intervalo: el tipo "
                "publicado anualizado, su media, la proporción de pagos positivos y lo "
                "acumulado por cada lado."
            ),
            (
                "What longs and shorts of a perpetual pay each other every interval: the "
                "published rate annualised, its mean, the share of positive payments and what "
                "each side accumulated."
            ),
        ),
        method=(
            (
                "Anualizado simple, como lo cotizan los exchanges: el tipo por los periodos de "
                "un año de 365 días (1095 si se paga cada 8 horas), sin componer. Un tipo "
                "positivo lo pagan los largos a los cortos; lo acumulado es la suma de lo que "
                "recibe una unidad de nominal (negativo: lo que paga)."
            ),
            (
                "Simple annualisation, as exchanges quote it: the rate times the periods of a "
                "365-day year (1095 when paid every 8 hours), not compounded. A positive rate "
                "is paid by longs to shorts; the accumulated figure is the sum of what a unit "
                "of notional receives (negative: what it pays)."
            ),
        ),
        limits=(
            ("No compone y supone un nominal constante; cada exchange tiene su funding."),
            (
                "It does not compound and assumes a constant notional; each exchange has its "
                "own funding."
            ),
        ),
        adrs=(31, 41),
    ),
    MethodNote(
        key="book_depth",
        area=Area.MARKET,
        title=("Profundidad del libro", "Order book depth"),
        definition=(
            (
                "Cuánto hay para comprar y para vender cerca del precio, por bandas de "
                "distancia: la liquidez de la banda y su desequilibrio."
            ),
            (
                "How much rests to buy and to sell near the price, by bands of distance: the "
                "band's liquidity and its imbalance."
            ),
        ),
        method=(
            (
                "Liquidez = demanda + oferta dentro de la banda; desequilibrio = (demanda - "
                "oferta) / (demanda + oferta), entre -1 y 1 (positivo: más demanda). Sobre la "
                "última instantánea de cada periodo."
            ),
            (
                "Liquidity = bids + asks within the band; imbalance = (bids - asks) / (bids + "
                "asks), from -1 to 1 (positive: more bids). On the last snapshot of each "
                "period."
            ),
        ),
        limits=(
            (
                "El libro cambia en segundos y sus órdenes se pueden retirar: es una foto, no "
                "una promesa de ejecución."
            ),
            (
                "The book changes within seconds and its orders can be withdrawn: it is a "
                "snapshot, not a promise of execution."
            ),
        ),
        adrs=(44,),
    ),
    MethodNote(
        key="session_vwap",
        area=Area.MARKET,
        title=("VWAP de la sesión", "Session VWAP"),
        definition=(
            (
                "El precio medio que pagó el mercado desde que abrió la sesión, ponderado por "
                "lo que se negoció a cada precio, y su dispersión: las bandas a una y dos "
                "desviaciones dicen lo lejos que está el precio de ese medio."
            ),
            (
                "The average price the market paid since the session opened, weighted by what "
                "traded at each price, and its dispersion: the bands at one and two deviations "
                "say how far the price is from that average."
            ),
        ),
        method=(
            (
                "Sobre las operaciones una a una: suma acumulada de precio por cantidad entre "
                "suma acumulada de cantidad, que vuelve a empezar al abrir cada sesión (un día "
                "en la zona horaria del mercado; UTC en cripto). La desviación es la típica de "
                "los precios alrededor del VWAP, ponderada por cantidad. En cada vela, el valor "
                "tras su última operación; la distancia es (último precio - VWAP) / desviación. "
                "Si la cinta empieza después de abrir la sesión, la cifra es el VWAP desde el "
                "inicio de la cinta, y «desde» lo dice."
            ),
            (
                "On the trades one by one: the running sum of price times quantity over the "
                "running sum of quantity, restarted when each session opens (a day in the "
                "market's timezone; UTC for crypto). The deviation is the quantity-weighted "
                "standard deviation of the prices around the VWAP. Each bar shows the value "
                "after its last trade; the distance is (last price - VWAP) / deviation. When "
                "the tape starts after the session opened, the figure is the VWAP since the "
                "tape started, and 'since' says so."
            ),
        ),
        limits=(
            (
                "Es el VWAP de un exchange, no el del mercado entero. Las bandas no son un "
                "intervalo de confianza: los precios no siguen una normal y una distancia de "
                "dos desviaciones no es una probabilidad."
            ),
            (
                "It is one exchange's VWAP, not the whole market's. The bands are not a "
                "confidence interval: prices are not normal, and a distance of two deviations "
                "is not a probability."
            ),
        ),
        adrs=(73,),
    ),
    MethodNote(
        key="large_trades",
        area=Area.MARKET,
        title=("Grandes operaciones", "Large trades"),
        definition=(
            (
                "Las órdenes cuyo valor llega a un umbral (las «ballenas»): cuántas hubo, qué "
                "parte del dinero de la ventana movieron y hacia qué lado empujaron."
            ),
            (
                "The orders whose value reaches a threshold (the 'whales'): how many there "
                "were, what share of the window's money they moved and which way they pushed."
            ),
        ),
        method=(
            (
                "Primero se juntan las operaciones consecutivas del mismo instante y del mismo "
                "lado agresor, que son una orden barriendo varios niveles del libro; su precio "
                "es su VWAP. El umbral es un valor en la divisa de cotización (100.000 dólares) "
                "o un percentil del valor de las órdenes de la ventana. Cuota = su valor / el "
                "de toda la cinta; desequilibrio = (compras - ventas) / (compras + ventas) de "
                "su valor, entre -1 y 1."
            ),
            (
                "Consecutive trades of the same moment and the same aggressor side, one order "
                "sweeping several levels of the book, are joined first; their price is their "
                "VWAP. The threshold is a value in the quote currency (100,000 dollars) or a "
                "percentile of the value of the window's orders. Share = their value / the "
                "whole tape's; imbalance = (buys - sells) / (buys + sells) of their value, from "
                "-1 to 1."
            ),
        ),
        limits=(
            (
                "Dos tomadores del mismo lado en el mismo milisegundo cuentan como uno, y una "
                "orden troceada en el tiempo, como varias pequeñas. Un percentil es relativo a "
                "la ventana: una ventana tranquila tiene sus propias grandes operaciones."
            ),
            (
                "Two takers on the same side in the same millisecond count as one, and an order "
                "sliced over time as several small ones. A percentile is relative to the "
                "window: a quiet window has its own large trades."
            ),
        ),
        adrs=(73,),
    ),
    # ── Technical analysis ──
    MethodNote(
        key="indicators",
        area=Area.TECHNICAL,
        title=("Indicadores técnicos", "Technical indicators"),
        definition=(
            (
                "El último valor de cada indicador (RSI, medias, MACD, bandas...) y, en los "
                "relativos, su percentil: dónde cae ese valor en su propia historia."
            ),
            (
                "The latest value of each indicator (RSI, averages, MACD, bands...) and, for "
                "the relative ones, its percentile: where that value falls in its own history."
            ),
        ),
        method=(
            (
                "Fórmulas convencionales sobre las velas de la serie, comprobadas contra "
                "CryptoWorld. Un indicador que necesita una columna que la serie no tiene (el "
                "volumen de un índice) se omite; nunca se calcula con sustitutos."
            ),
            (
                "Conventional formulas on the series' bars, checked against CryptoWorld. An "
                "indicator that needs a column the series lacks (an index's volume) is left "
                "out; it is never computed from substitutes."
            ),
        ),
        limits=(
            (
                "Describen el precio pasado; por sí solos no tienen una ventaja demostrada "
                "(eso lo prueban los controles de robustez)."
            ),
            (
                "They describe the past price; on their own they have no proven edge (the "
                "robustness controls test that)."
            ),
        ),
        references=(_WILDER, _MURPHY),
        adrs=(34, 37),
    ),
    MethodNote(
        key="patterns",
        area=Area.TECHNICAL,
        title=("Patrones de precio", "Price patterns"),
        definition=(
            "Cuántas veces aparece cada patrón de velas o de sesión en la serie.",
            "How many times each candle or session pattern appears in the series.",
        ),
        method=(
            (
                "Reglas causales: un patrón se fecha en la vela en que se conoce, nunca antes. "
                "Uno que necesita una columna que la serie no tiene se omite."
            ),
            (
                "Causal rules: a pattern is dated at the bar it becomes known, never earlier. "
                "One that needs a column the series lacks is left out."
            ),
        ),
        limits=(
            "Es una frecuencia, no una probabilidad de lo que viene después.",
            "It is a frequency, not a probability of what comes next.",
        ),
        adrs=(35,),
    ),
    MethodNote(
        key="structure",
        area=Area.TECHNICAL,
        title=("Estructura de precio", "Price structure"),
        definition=(
            (
                "Soportes y resistencias con sus toques y su distancia al cierre, el último "
                "tramo con sus niveles de Fibonacci y las divergencias entre el precio y el "
                "RSI."
            ),
            (
                "Supports and resistances with their touches and their distance from the "
                "close, the last swing with its Fibonacci levels and the divergences between "
                "the price and the RSI."
            ),
        ),
        method=(
            (
                "Un pivote es un máximo (o un mínimo) que domina k velas a cada lado y solo se "
                "conoce k velas después. Los niveles agrupan pivotes cercanos; su fuerza es "
                "cuántos los tocaron, y son soporte o resistencia según su lado del último "
                "cierre. Fibonacci retrocede el tramo entre el máximo y el mínimo recientes "
                "desde el extremo más reciente; una divergencia compara los dos últimos "
                "pivotes del cierre con el RSI."
            ),
            (
                "A pivot is a high (or a low) that dominates k bars on each side and is only "
                "known k bars later. Levels group nearby pivots; their strength is how many "
                "touched them, and they are a support or a resistance by their side of the "
                "last close. Fibonacci retraces the swing between the recent high and low "
                "from the latest extreme; a divergence compares the close's last two pivots "
                "with the RSI."
            ),
        ),
        limits=(
            (
                "Es descriptiva y depende de k y de la tolerancia; un nivel no garantiza que el "
                "precio reaccione."
            ),
            (
                "It is descriptive and depends on k and the tolerance; a level does not "
                "guarantee the price will react."
            ),
        ),
        references=(_MURPHY,),
        adrs=(36,),
    ),
    MethodNote(
        key="trend",
        area=Area.TECHNICAL,
        title=("Tendencia de fondo", "Background trend"),
        definition=(
            (
                "Si el precio está por encima o por debajo de su media larga y hacia dónde va "
                "su media media: alcista, bajista o lateral."
            ),
            (
                "Whether the price is above or below its long average and where its medium "
                "average is heading: up, down or sideways."
            ),
        ),
        method=(
            (
                "El cierre frente a su media simple de 200 velas y la pendiente de su media "
                "exponencial de 50 velas en las últimas 10 (más de un 0,3\u00a0% en un sentido "
                "cuenta). En series cortas, medias más cortas, que el resultado nombra."
            ),
            (
                "The close against its 200-bar simple average and the slope of its 50-bar "
                "exponential average over the last 10 bars (more than 0.3% either way counts). "
                "Short series use shorter averages, which the result names."
            ),
        ),
        limits=(
            ("Llega tarde por construcción: confirma las tendencias, no las anticipa."),
            "It is late by construction: it confirms trends, it does not anticipate them.",
        ),
        references=(_MURPHY,),
        adrs=(38,),
    ),
    MethodNote(
        key="signal_panel",
        area=Area.TECHNICAL,
        title=("Panel de señales", "Signal panel"),
        definition=(
            (
                "Lo que dicen las reglas técnicas en la última vela: cuántas apuntan arriba, "
                "abajo o a ningún sitio, y su puntuación neta en total, en las de tendencia y "
                "en las de reversión."
            ),
            (
                "What the technical rules say on the last bar: how many point up, down or "
                "nowhere, and their net score overall, for the trend rules and for the "
                "reversal ones."
            ),
        ),
        method=(
            (
                "Cada regla vale +1 si es alcista, -1 si es bajista y 0 si es neutral; la "
                "puntuación es su media, entre -1 y 1."
            ),
            (
                "Each rule counts +1 if bullish, -1 if bearish and 0 if neutral; the score is "
                "their mean, from -1 to 1."
            ),
        ),
        limits=(
            "Cuenta reglas sin ponderarlas por su acierto: todas valen lo mismo.",
            "It counts rules without weighting them by their hit rate: all count the same.",
        ),
        adrs=(38,),
    ),
    MethodNote(
        key="confluence",
        area=Area.TECHNICAL,
        title=("Confluencia de marcos temporales", "Timeframe confluence"),
        definition=(
            (
                "Si los marcos temporales coinciden: la alineación (media ponderada de sus "
                "puntuaciones, entre -1 y 1) y el acuerdo (proporción de marcos que apuntan en "
                "el sentido dominante). La alineación es la puntuación del pilar técnico de la "
                "ficha."
            ),
            (
                "Whether the timeframes agree: the alignment (weighted mean of their scores, "
                "from -1 to 1) and the agreement (share of frames that point the dominant "
                "way). The alignment is the score of the card's technical pillar."
            ),
        ),
        method=(
            (
                "El marco más fino pesa 1 y cada uno más grueso, uno más, porque la tendencia "
                "de fondo pesa más que el ruido. Un marco que no se puede leer (sin fuente o "
                "con pocas velas) no cuenta ni pesa."
            ),
            (
                "The finest frame weighs 1 and each coarser one, one more, because the "
                "background trend outranks the noise. A frame that cannot be read (no source, "
                "or too few bars) neither counts nor weighs."
            ),
        ),
        limits=(
            (
                "Los pesos son una convención, no se han aprendido; los marcos de un mismo "
                "activo no son pruebas independientes."
            ),
            (
                "The weights are a convention, not learnt; the frames of one asset are not "
                "independent evidence."
            ),
        ),
        adrs=(38, 40),
    ),
    # ── Fundamentals ──
    MethodNote(
        key="statement_publication",
        area=Area.FUNDAMENTALS,
        title=("Cuándo se publicaron las cuentas", "When the accounts became public"),
        definition=(
            (
                "El día en que cada ejercicio (o trimestre) de un emisor se hizo público, como "
                "muy tarde, y cómo se sabe: la fecha de presentación que da la fuente, el día "
                "en que la fuente ya lo servía o el plazo legal tras el cierre. Toda lectura "
                "en una fecha usa solo lo publicado hasta ese día."
            ),
            (
                "The day each fiscal year (or quarter) of an issuer became public, at the "
                "latest, and how that is known: the filing date the source gives, the day the "
                "source already served it or the legal deadline after the period end. Every "
                "reading on a date uses only what was public by that day."
            ),
        ),
        method=(
            (
                "Con fecha de presentación, esa: la de EDGAR (SEC) es la de la primera "
                "presentación que informó del periodo, y cada cifra es la de esa presentación, "
                "no una reexpresión posterior; una cifra que el emisor solo empezó a etiquetar "
                "después no se lleva hacia atrás. Sin ella (Yahoo), el cierre más 120 días "
                "(anual) o 90 (trimestral), los plazos europeos, más largos que los de la SEC; "
                "si la fuente ya servía el periodo antes, el día en que se leyó (en UTC)."
            ),
            (
                "With a filing date, that one: EDGAR's (the SEC) is the first filing that "
                "reported the period, and each figure is that filing's, not a later "
                "restatement; a figure the issuer only began to tag later is not carried back. "
                "Without one (Yahoo), the period end plus 120 days (annual) or 90 (quarterly), "
                "the EU deadlines, longer than the SEC's; if the source already served the "
                "period earlier, the day it was read (in UTC)."
            ),
        ),
        limits=(
            (
                "El plazo legal es prudente: casi todas las empresas publican antes, así que "
                "el dato se conoce tarde, nunca pronto. Las cifras de Yahoo pueden estar ya "
                "reexpresadas; las de EDGAR no, pero un periodo anterior a sus presentaciones "
                "en XBRL (2009-2011) se fecha por el informe siguiente, que lo repite. Se fecha "
                "por día: lo presentado tras el cierre cuenta desde la sesión siguiente."
            ),
            (
                "The legal deadline is prudent: almost every company publishes earlier, so the "
                "figure is known late, never early. Yahoo's figures may already be restated; "
                "EDGAR's are not, but a period before its XBRL filings (2009-2011) is dated by "
                "the next report, which repeats it. It is dated by day: what was filed after "
                "the close counts from the next session."
            ),
        ),
        adrs=(9, 82, 85),
    ),
    MethodNote(
        key="issuer_profile",
        area=Area.FUNDAMENTALS,
        title=("Perfil del emisor", "Issuer profile"),
        definition=(
            (
                "Quién está detrás de un activo, como lo dice su fuente el día en que se lee: "
                "nombre, clasificación, cierre del ejercicio, constitución y sede, *tickers*, "
                "nombres anteriores y últimas presentaciones al regulador."
            ),
            (
                "Who is behind an instrument, as its source says it on the day it is read: "
                "name, classification, fiscal year end, incorporation and seat, tickers, "
                "former names and latest filings with the regulator."
            ),
        ),
        method=(
            (
                "Para un *ticker* estadounidense, EDGAR (SEC): la industria es el código SIC y "
                "el sector, su división (los dos primeros dígitos); solo los informes que lee "
                "un inversor (10-K, 10-Q, 8-K, 20-F, 6-K, juntas, registros y avisos de "
                "retraso), por el momento en que la SEC los hizo públicos. Para el resto, la "
                "búsqueda de Yahoo: el resultado con el símbolo exacto, con su sector e "
                "industria en la clasificación de Yahoo. Lo que la fuente deja vacío no aparece."
            ),
            (
                "For a US ticker, EDGAR (the SEC): the industry is the SIC code and the sector "
                "its division (the first two digits); only the reports an investor reads "
                "(10-K, 10-Q, 8-K, 20-F, 6-K, meetings, registrations and late notices), by "
                "the moment the SEC made them public. For the rest, Yahoo's search: the result "
                "with the exact symbol, with its sector and industry in Yahoo's classification. "
                "What the source leaves empty is absent."
            ),
        ),
        limits=(
            (
                "Es una foto de hoy: el sector, el domicilio o la bolsa no llevan fecha, y "
                "agrupar el pasado por ellos usa lo que entonces no se sabía. Los esquemas "
                "(SIC, Yahoo) no se traducen entre sí: no se comparan dos sectores de esquemas "
                "distintos. Yahoo no da identificadores, domicilio, ejercicio ni presentaciones."
            ),
            (
                "It is a snapshot of today: the sector, the seat or the exchange carry no date, "
                "and grouping the past by them uses what was not known then. The schemes (SIC, "
                "Yahoo) are not translated into each other: two sectors of different schemes "
                "are not compared. Yahoo gives no identifiers, seat, fiscal year or filings."
            ),
        ),
        adrs=(85, 86),
    ),
    MethodNote(
        key="margins",
        area=Area.FUNDAMENTALS,
        title=("Márgenes", "Margins"),
        definition=(
            (
                "Qué parte de cada euro de ventas queda en cada escalón de la cuenta de "
                "resultados: margen bruto, operativo y neto."
            ),
            (
                "How much of each unit of revenue is left at each step of the income "
                "statement: gross, operating and net margin."
            ),
        ),
        method=(
            (
                "Beneficio bruto, resultado operativo y beneficio neto entre los ingresos del "
                "mismo periodo; con trimestres, los últimos doce meses de cada cosa. Si los "
                "ingresos no son positivos, o el emisor no presenta la partida, el margen "
                "queda indefinido."
            ),
            (
                "Gross profit, operating income and net income over the revenue of the same "
                "period; with quarters, the trailing twelve months of each. If revenue is not "
                "positive, or the issuer does not report the item, the margin is undefined."
            ),
        ),
        limits=(
            (
                "Un banco o una aseguradora no presentan beneficio bruto ni resultado "
                "operativo: sus márgenes no se comparan con los de una industrial. Partidas "
                "extraordinarias inflan o hunden un año sin que cambie el negocio."
            ),
            (
                "A bank or an insurer reports no gross profit nor operating income: their "
                "margins do not compare with an industrial's. One-off items inflate or sink a "
                "year without any change in the business."
            ),
        ),
        references=(_PENMAN,),
        adrs=(82,),
    ),
    MethodNote(
        key="returns_on_capital",
        area=Area.FUNDAMENTALS,
        title=("Rentabilidad sobre el capital (DuPont)", "Returns on capital (DuPont)"),
        definition=(
            (
                "Cuánto gana la empresa por cada euro de sus fondos propios (ROE) y de sus "
                "activos (ROA), y de dónde sale: ROE = margen neto · rotación de activos · "
                "multiplicador del capital."
            ),
            (
                "How much the company earns on each unit of its equity (ROE) and of its assets "
                "(ROA), and where it comes from: ROE = net margin · asset turnover · equity "
                "multiplier."
            ),
        ),
        method=(
            (
                "Beneficio neto entre la media de los fondos propios (o de los activos) al "
                "cierre y un año antes, que debe estar a entre 350 y 380 días; el primer año "
                "no tiene media y queda indefinido. La descomposición es exacta: el producto de "
                "sus tres factores es el ROE. Con trimestres, el beneficio son los últimos doce "
                "meses."
            ),
            (
                "Net income over the average equity (or assets) at the period end and a year "
                "before, which must lie 350 to 380 days earlier; the first year has no average "
                "and is undefined. The decomposition is exact: the product of its three "
                "factors is the ROE. With quarters, the income is the trailing twelve months."
            ),
        ),
        limits=(
            (
                "Unos fondos propios negativos o diminutos (recompras, pérdidas acumuladas) "
                "dejan el ROE indefinido o enorme sin que el negocio sea mejor. El valor "
                "contable no es el de mercado: un ROE alto puede estar ya pagado en el precio."
            ),
            (
                "Negative or tiny equity (buybacks, accumulated losses) leaves the ROE "
                "undefined or huge without a better business. Book value is not market value: "
                "a high ROE may already be paid for in the price."
            ),
        ),
        references=(_PENMAN,),
        adrs=(82,),
    ),
    MethodNote(
        key="leverage",
        area=Area.FUNDAMENTALS,
        title=("Endeudamiento", "Leverage"),
        definition=(
            (
                "Cuánta deuda soporta la empresa: deuda sobre fondos propios, deuda neta "
                "sobre EBITDA (años de beneficio operativo para pagarla) y cobertura de "
                "intereses (cuántas veces el EBIT paga los intereses)."
            ),
            (
                "How much debt the company carries: debt over equity, net debt over EBITDA "
                "(years of operating profit to repay it) and interest coverage (how many times "
                "EBIT pays the interest)."
            ),
        ),
        method=(
            (
                "Deuda total entre fondos propios al cierre; deuda total menos caja entre EBIT "
                "más amortizaciones, ambos como se presentan; EBIT entre el valor absoluto del "
                "gasto financiero. Un denominador no positivo deja la cifra indefinida; una "
                "deuda neta negativa (más caja que deuda) da un cociente negativo."
            ),
            (
                "Total debt over equity at the period end; total debt less cash over EBIT plus "
                "depreciation and amortisation, both as reported; EBIT over the absolute "
                "interest expense. A non-positive denominator leaves the figure undefined; a "
                "negative net debt (more cash than debt) gives a negative ratio."
            ),
        ),
        limits=(
            (
                "En un banco la deuda es su materia prima y el gasto financiero, su coste de "
                "ventas: deuda neta sobre EBITDA y cobertura de intereses no significan lo "
                "mismo y no se comparan con las de otros sectores. Los arrendamientos cuentan "
                "como deuda solo si la fuente los incluye."
            ),
            (
                "For a bank, debt is its raw material and interest its cost of sales: net "
                "debt over EBITDA and interest coverage do not mean the same and do not "
                "compare with other sectors. Leases count as debt only if the source "
                "includes them."
            ),
        ),
        references=(_PENMAN,),
        adrs=(82,),
    ),
    MethodNote(
        key="cash_and_liquidity",
        area=Area.FUNDAMENTALS,
        title=("Caja, liquidez e impuestos", "Cash, liquidity and taxes"),
        definition=(
            (
                "Si el beneficio se convierte en caja y adónde va: margen de caja libre, "
                "conversión en caja, reparto de dividendos (payout), liquidez a corto plazo "
                "(activo corriente sobre pasivo corriente) y tipo impositivo efectivo."
            ),
            (
                "Whether earnings turn into cash and where it goes: free cash flow margin, "
                "cash conversion, dividend payout, short-term liquidity (current assets over "
                "current liabilities) and the effective tax rate."
            ),
        ),
        method=(
            (
                "Caja libre entre ingresos; flujo de caja operativo entre beneficio neto; "
                "dividendos pagados entre beneficio neto; activo corriente entre pasivo "
                "corriente al cierre; impuesto sobre beneficios entre beneficio antes de "
                "impuestos. Con trimestres, los flujos son los últimos doce meses. Un "
                "denominador no positivo deja la cifra indefinida: con pérdidas no hay payout."
            ),
            (
                "Free cash flow over revenue; operating cash flow over net income; dividends "
                "paid over net income; current assets over current liabilities at the period "
                "end; tax provision over pretax income. With quarters, flows are the trailing "
                "twelve months. A non-positive denominator leaves the figure undefined: with a "
                "loss there is no payout."
            ),
        ),
        limits=(
            (
                "El payout no incluye las recompras de acciones. Un banco no separa activo y "
                "pasivo corriente, así que no tiene ratio de liquidez. La caja libre de la "
                "fuente resta la inversión de mantenimiento y la de crecimiento por igual."
            ),
            (
                "The payout leaves out share buybacks. A bank does not split current assets "
                "and liabilities, so it has no current ratio. The source's free cash flow "
                "subtracts maintenance and growth investment alike."
            ),
        ),
        references=(_PENMAN,),
        adrs=(82,),
    ),
    MethodNote(
        key="earnings_per_share",
        area=Area.FUNDAMENTALS,
        title=("Beneficio por acción", "Earnings per share"),
        definition=(
            (
                "El beneficio atribuible a los accionistas que corresponde a cada acción, en "
                "la divisa de las cuentas."
            ),
            (
                "The earnings attributable to shareholders that fall to each share, in the "
                "reporting currency."
            ),
        ),
        method=(
            (
                "Beneficio neto atribuible entre las acciones en circulación al cierre del "
                "periodo; con trimestres, el beneficio de los últimos doce meses."
            ),
            (
                "Net income attributable to shareholders over the shares outstanding at the "
                "period end; with quarters, the trailing twelve months' income."
            ),
        ),
        limits=(
            (
                "No es el BPA diluido ni el de las acciones medias del periodo, que la fuente "
                "no da: con ampliaciones o recompras difiere del publicado. Un split cambia el "
                "número de acciones y rompe la comparación con los años anteriores. Si la "
                "acción cotiza en otra divisa que la de las cuentas, el BPA no se compara "
                "directamente con el precio."
            ),
            (
                "It is not the diluted EPS nor that of the period's average shares, which the "
                "source does not give: with issues or buybacks it differs from the published "
                "one. A split changes the share count and breaks the comparison with earlier "
                "years. If the share trades in another currency than the accounts', the EPS "
                "does not compare directly with the price."
            ),
        ),
        references=(_PENMAN,),
        adrs=(82,),
    ),
    MethodNote(
        key="fundamental_growth",
        area=Area.FUNDAMENTALS,
        title=("Crecimiento", "Growth"),
        definition=(
            (
                "Cuánto cambiaron los ingresos, el beneficio neto y el BPA frente al mismo "
                "periodo un año antes."
            ),
            ("How much revenue, net income and EPS changed against the same period a year before."),
        ),
        method=(
            (
                "x_t / x_(t-1 año) - 1, con la base a entre 350 y 380 días y positiva; con "
                "trimestres, los últimos doce meses frente a los de un año antes, nunca un "
                "trimestre frente al anterior, que mezcla estaciones. Un periodo que falta "
                "deja la cifra indefinida: no se salta al anterior."
            ),
            (
                "x_t / x_(t-1 year) - 1, with the base 350 to 380 days earlier and positive; "
                "with quarters, the trailing twelve months against those a year before, never "
                "a quarter against the previous one, which mixes seasons. A missing period "
                "leaves the figure undefined: it does not skip to the earlier one."
            ),
        ),
        limits=(
            (
                "Desde una base pequeña, el crecimiento es enorme y no dice nada; desde una "
                "pérdida, no está definido. Una adquisición hace crecer los ingresos sin "
                "crecimiento orgánico."
            ),
            (
                "From a small base, growth is huge and says nothing; from a loss, it is not "
                "defined. An acquisition grows revenue with no organic growth."
            ),
        ),
        references=(_PENMAN,),
        adrs=(82,),
    ),
    MethodNote(
        key="share_splits",
        area=Area.FUNDAMENTALS,
        title=("Splits de la acción", "Share splits"),
        definition=(
            (
                "Cuántas acciones nuevas recibió cada accionista por cada antigua, el día en "
                "que la acción empezó a cotizar así (su día ex). Un contrasplit tiene una razón "
                "menor que uno, y una ampliación liberada (un *scrip*) también cuenta."
            ),
            (
                "How many new shares each shareholder received per old one, on the day the "
                "share began to trade that way (its ex-day). A reverse split has a ratio below "
                "one, and a bonus issue (a scrip) counts too."
            ),
        ),
        method=(
            (
                "Se leen de la fuente con el día ex en la zona horaria de su mercado; dos el "
                "mismo día se multiplican. Las acciones de un periodo se pasan a la unidad del "
                "precio multiplicándolas por los splits posteriores a su cierre: todos si el "
                "precio está ajustado por splits, o solo hasta la sesión si no lo está. Así "
                "el beneficio por acción y la capitalización comparan a través de un split."
            ),
            (
                "They are read from the source with the ex-day in their market's time zone; "
                "two on one day multiply. A period's shares are put in the unit of the price "
                "by multiplying them by the splits after its end: all of them if the price is "
                "split-adjusted, or only those up to the session if it is not. So earnings per "
                "share and market cap compare across a split."
            ),
        ),
        limits=(
            (
                "Un split no cambia el valor de nada: solo la unidad en que se cuenta una "
                "acción. Si la fuente omite uno, la capitalización y el beneficio por acción "
                "de antes quedan en otra unidad; el contrato de la fuente lo vigila, pero no "
                "puede saber lo que no publica."
            ),
            (
                "A split changes the value of nothing: only the unit a share is counted in. If "
                "the source omits one, the market cap and the earnings per share before it are "
                "in another unit; the source's contract watches it, but cannot know what the "
                "source does not publish."
            ),
        ),
        adrs=(83,),
    ),
    MethodNote(
        key="market_cap_and_ev",
        area=Area.FUNDAMENTALS,
        title=("Capitalización y valor de empresa", "Market cap and enterprise value"),
        definition=(
            (
                "Lo que el mercado pagaba por la empresa entera en cada sesión: sus acciones "
                "(capitalización), y sus acciones más su deuda neta (valor de empresa, lo que "
                "costaría comprarla libre de deudas)."
            ),
            (
                "What the market paid for the whole company on each session: its shares "
                "(market cap), and its shares plus its net debt (enterprise value, what buying "
                "it free of debt would cost)."
            ),
        ),
        method=(
            (
                "El cierre de la sesión por las acciones del último periodo publicado antes "
                "de ella, en la unidad del precio (con sus splits). El valor de empresa suma "
                "la deuda y resta la caja de ese periodo; si falta una de las dos, queda "
                "indefinido, nunca se toma como cero."
            ),
            (
                "The session's close times the shares of the last period published before it, "
                "in the unit of the price (with its splits). The enterprise value adds that "
                "period's debt and subtracts its cash; if either is missing it is undefined, "
                "never taken as zero."
            ),
        ),
        limits=(
            (
                "Usa las acciones al cierre del periodo, no las de cada día: una recompra o "
                "una ampliación se ve en el siguiente cierre publicado. En un banco, la deuda "
                "es su materia prima y el valor de empresa no significa lo que en una "
                "industrial. Los intereses minoritarios y las preferentes no se suman."
            ),
            (
                "It uses the shares at the period end, not each day's: a buyback or an issue "
                "shows at the next published period. In a bank, debt is its raw material and "
                "the enterprise value does not mean what it does in an industrial. Minority "
                "interests and preferred shares are not added."
            ),
        ),
        references=(_DAMODARAN,),
        adrs=(83,),
    ),
    MethodNote(
        key="valuation_multiples",
        area=Area.FUNDAMENTALS,
        title=("Múltiplos de valoración", "Valuation multiples"),
        definition=(
            (
                "Cuántas veces paga el mercado una magnitud de la empresa: su beneficio (PER), "
                "su valor contable (P/VC), sus ventas (P/V) y, sobre el valor de empresa, su "
                "EBITDA y sus ventas. Más alto es más caro, o más crecimiento esperado."
            ),
            (
                "How many times the market pays for a figure of the company: its earnings "
                "(P/E), its book value (P/B), its sales (P/S) and, on the enterprise value, its "
                "EBITDA and sales. Higher is dearer, or more growth expected."
            ),
        ),
        method=(
            (
                "Capitalización (o valor de empresa) entre la cifra de los doce meses del "
                "último periodo publicado antes de la sesión: el ejercicio, o sus cuatro "
                "últimos trimestres; el valor contable, al cierre. Un periodo publicado ese "
                "mismo día cuenta desde la sesión siguiente. EBITDA es EBIT más amortizaciones. "
                "Un denominador que no es positivo (pérdidas, patrimonio negativo) deja el "
                "múltiplo indefinido: un PER negativo ordenaría a la empresa como la más barata."
            ),
            (
                "Market cap (or enterprise value) over the twelve-month figure of the last "
                "period published before the session: its fiscal year, or its last four "
                "quarters; book value at its end. A period published that same day counts from "
                "the next session. EBITDA is EBIT plus depreciation and amortisation. A "
                "denominator that is not positive (a loss, a negative book) leaves the multiple "
                "undefined: a negative P/E would rank the company as the cheapest."
            ),
        ),
        limits=(
            (
                "Un múltiplo bajo no es una oportunidad por sí mismo: puede ser un negocio que "
                "se deteriora. Compara mal entre sectores (un banco no se mira por EV/EBITDA) y "
                "lee cifras contables con meses de retraso. Sin la fecha de presentación, el "
                "periodo se fecha por su plazo legal: llega tarde, nunca pronto."
            ),
            (
                "A low multiple is not an opportunity by itself: it may be a business in "
                "decline. It compares badly across sectors (a bank is not read by EV/EBITDA) "
                "and reads accounting figures months late. Without the filing date, the period "
                "is dated by its legal deadline: late, never early."
            ),
        ),
        references=(_DAMODARAN, _PENMAN),
        adrs=(83,),
    ),
    MethodNote(
        key="valuation_yields",
        area=Area.FUNDAMENTALS,
        title=("Rentabilidades sobre el precio", "Yields on the price"),
        definition=(
            (
                "Lo que la empresa gana, genera en caja o devuelve al accionista por cada euro "
                "de su capitalización: rentabilidad por beneficio (la inversa del PER), por "
                "flujo de caja libre, por dividendo y del accionista (dividendos y recompras)."
            ),
            (
                "What the company earns, generates in cash or returns to shareholders per unit "
                "of its market cap: earnings yield (the inverse of the P/E), free cash flow "
                "yield, dividend yield and shareholder yield (dividends and buybacks)."
            ),
        ),
        method=(
            (
                "La cifra de los doce meses del último periodo publicado antes de la sesión "
                "entre su capitalización. Los dividendos y las recompras son los pagados en "
                "caja. La rentabilidad por beneficio conserva el signo: unas pérdidas la dejan "
                "negativa, a diferencia del PER. Un pago que la fuente no da deja la "
                "rentabilidad indefinida, no en cero."
            ),
            (
                "The twelve-month figure of the last period published before the session over "
                "its market cap. Dividends and buybacks are those paid in cash. The earnings "
                "yield keeps its sign: a loss makes it negative, unlike the P/E. A payment the "
                "source does not give leaves the yield undefined, not zero."
            ),
        ),
        limits=(
            (
                "Mira hacia atrás: el dividendo del último año no garantiza el siguiente. Un "
                "flujo de caja puntual (una venta de activos) o una recompra financiada con "
                "deuda inflan la rentabilidad sin que el negocio rinda más."
            ),
            (
                "It looks back: last year's dividend does not promise the next. A one-off cash "
                "flow (an asset sale) or a buyback funded with debt inflate the yield without "
                "a better business."
            ),
        ),
        references=(_DAMODARAN,),
        adrs=(83,),
    ),
    MethodNote(
        key="valuation_percentile",
        area=Area.FUNDAMENTALS,
        title=("Valoración frente a su historia", "Valuation against its own history"),
        definition=(
            (
                "Dónde está el múltiplo de hoy entre los suyos de la ventana (cinco años por "
                "defecto): 0,1 en el PER es más barato que nueve sesiones de cada diez; 0,9, "
                "más caro."
            ),
            (
                "Where today's multiple stands among its own in the window (five years by "
                "default): 0.1 on the P/E is cheaper than nine sessions in ten; 0.9, dearer."
            ),
        ),
        method=(
            (
                "La fracción de las sesiones de la ventana, la última incluida, con un valor "
                "igual o menor que el último. Las sesiones sin valor (antes de que hubiera un "
                "periodo publicado, o con el múltiplo indefinido) no cuentan; con menos de dos "
                "valores, o con el último indefinido, no hay percentil."
            ),
            (
                "The fraction of the window's sessions, the last included, with a value at or "
                "below the last. Sessions without a value (before any period was published, or "
                "with the multiple undefined) do not count; with fewer than two values, or the "
                "last undefined, there is no percentile."
            ),
        ),
        limits=(
            (
                "Compara la empresa consigo misma, no con su sector ni con el mercado. Las "
                "sesiones de una ventana no son independientes: el percentil describe, no es "
                "una probabilidad. La fuente guarda pocos años de cuentas, así que la ventana "
                "real puede ser más corta que la pedida."
            ),
            (
                "It compares the company with itself, not with its sector or the market. The "
                "sessions of a window are not independent: the percentile describes, it is not "
                "a probability. The source keeps few years of accounts, so the actual window "
                "may be shorter than asked."
            ),
        ),
        adrs=(83,),
    ),
    MethodNote(
        key="valuation_currency",
        area=Area.FUNDAMENTALS,
        title=("Cuentas en otra divisa", "Accounts in another currency"),
        definition=(
            (
                "Una empresa que presenta sus cuentas en una divisa y cotiza en otra (ASML, en "
                "euros y en dólares en Nueva York) se valora en la divisa del precio: cada "
                "cifra de sus cuentas se convierte con el tipo de cambio de esa sesión."
            ),
            (
                "A company that reports in one currency and trades in another (ASML, in euros "
                "and in dollars in New York) is valued in the currency of the price: each "
                "figure of its accounts is converted with that session's exchange rate."
            ),
        ),
        method=(
            (
                "El último fixing publicado del par en el día de la sesión (as-of, ADR-0014), "
                "con una antigüedad máxima de siete días; la sesión sin fixing se descarta, "
                "nunca se rellena. Las acciones no se convierten: son un número. Un recibo de "
                "depósito que representa varias acciones divide su número por esa proporción, "
                "que es un dato de entrada (uno por defecto)."
            ),
            (
                "The last fixing of the pair published on the day of the session (as-of, "
                "ADR-0014), at most seven days old; a session without one is dropped, never "
                "filled. Shares are not converted: they are a count. A depositary receipt that "
                "stands for several shares divides their number by that ratio, which is an "
                "input (one by default)."
            ),
        ),
        limits=(
            (
                "Las ratios entre dos cifras de las cuentas no cambian con el tipo de cambio; "
                "los múltiplos sí, porque el precio y las cuentas se miden en un mismo día. La "
                "fuente no publica cuántas acciones representa un recibo de depósito: si no es "
                "uno (TSM, 5), la capitalización y todos los múltiplos quedan multiplicados por "
                "esa proporción hasta que se indica."
            ),
            (
                "Ratios between two figures of the accounts do not change with the rate; the "
                "multiples do, as price and accounts are measured on the same day. The source "
                "does not say how many shares a depositary receipt stands for: unless it is one "
                "(TSM, 5), the market cap and every multiple are off by that ratio until it is "
                "given."
            ),
        ),
        adrs=(14, 84),
    ),
    # ── Data ──
    MethodNote(
        key="data_quality",
        area=Area.DATA,
        title=("Calidad de los datos", "Data quality"),
        definition=(
            (
                "Cuánto se puede confiar en la serie: las observaciones frente a las sesiones "
                "esperadas en el calendario del mercado, y cuántas incidencias hay de cada tipo "
                "(huecos, saltos, precios repetidos, velas incoherentes, atípicos)."
            ),
            (
                "How far the series can be trusted: the observations against the sessions "
                "expected on the market's calendar, and how many issues of each kind there are "
                "(gaps, jumps, repeated prices, inconsistent bars, outliers)."
            ),
        ),
        method=(
            (
                "Se detectan y se informan; nada se borra ni se modifica. Los atípicos, con "
                "puntuaciones z robustas (mediana y desviación absoluta mediana)."
            ),
            (
                "They are detected and reported; nothing is removed or altered. Outliers, with "
                "robust z-scores (median and median absolute deviation)."
            ),
        ),
        limits=(
            (
                "Detectar no es corregir: un precio erróneo sigue en los cálculos, y su "
                "incidencia lo avisa."
            ),
            (
                "Detecting is not correcting: a wrong price stays in the calculations, and its "
                "issue warns of it."
            ),
        ),
        adrs=(15,),
    ),
)

METHODOLOGY: Final[Mapping[str, MethodNote]] = MappingProxyType(
    {note.key: note for note in sorted(_NOTES, key=lambda n: list(Area).index(n.area))}
)
"""Every note by key, in the order of :class:`Area` (and, within one, as written)."""

_HEADINGS: Final[Mapping[str, Bilingual]] = MappingProxyType(
    {
        "title": ("Metodología", "Methodology"),
        "intro": (
            (
                "Cómo se calcula cada cifra de InvestingLab: qué es, cómo se obtiene y qué no "
                "dice. La API sirve este mismo catálogo en `/api/v1/methodology` y un test "
                "exige que cada cifra que publica tenga su nota. Este fichero se genera con "
                "`uv run just methodology`: no se edita a mano."
            ),
            (
                "How each figure of InvestingLab is computed: what it is, how it is obtained "
                "and what it does not say. The API serves this same catalogue at "
                "`/api/v1/methodology` and a test requires every figure it publishes to have "
                "its note. This file is generated with `uv run just methodology`: do not edit "
                "it by hand."
            ),
        ),
        "definition": ("Qué es", "What it is"),
        "method": ("Cómo se calcula", "How it is computed"),
        "limits": ("Qué no dice", "What it does not say"),
        "references": ("Referencias", "References"),
        "adrs": ("Decisiones", "Decisions"),
    }
)


def render_methodology(language: Language | str = Language.ES) -> MarkdownReport:
    """The whole catalogue as Markdown, area by area (``just methodology`` publishes it)."""
    lang = Language(language)
    index = 0 if lang is Language.ES else 1
    doc = MarkdownBuilder()
    doc.heading(_HEADINGS["title"][index], 1)
    doc.paragraph(_HEADINGS["intro"][index])
    area: Area | None = None
    for note in METHODOLOGY.values():
        if note.area is not area:
            area = note.area
            doc.heading(AREA_TITLES[area][index], 2)
        doc.heading(f"{note.title[index]} {{#{note.key}}}", 3)
        for part in ("definition", "method", "limits"):
            doc.paragraph(f"**{_HEADINGS[part][index]}.** {note.text(part, lang)}")
        if note.references:
            doc.paragraph(f"**{_HEADINGS['references'][index]}.**")
            doc.bullets(note.references)
        if note.adrs:
            links = ", ".join(
                f"[ADR-{number:04d}](../adr/{DECISIONS[number]}.md)" for number in note.adrs
            )
            doc.paragraph(f"**{_HEADINGS['adrs'][index]}.** {links}")
    return doc.build()


def main(argv: list[str] | None = None) -> int:
    """Write the catalogue in Spanish: ``python -m investinglab.reporting.methodology <file>``."""
    arguments = sys.argv[1:] if argv is None else argv
    render_methodology().save(Path(arguments[0] if arguments else "docs/guide/methodology.md"))
    return 0


if __name__ == "__main__":  # pragma: no cover - thin CLI wrapper
    raise SystemExit(main())
