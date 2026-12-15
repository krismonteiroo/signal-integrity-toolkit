"""Interface text in English and Portuguese.

What gets translated and what does not is a deliberate line. The connecting
prose is translated; the engineering vocabulary is not. "Return loss",
"insertion loss", "group delay" and "tan δ" are written in English in
Portuguese-language SI work, on Portuguese-language datasheets and in
Portuguese-language reports, and translating them would make the interface
harder to read for exactly the people who use it, not easier. The same goes
for parameter names: S21 is S21 in both languages.

Keys are grouped by where they appear. A missing key falls back to English
rather than showing the key itself, so a gap degrades into a usable interface
instead of a broken one.
"""

from __future__ import annotations

from typing import Literal

__all__ = ["DEFAULT_LANGUAGE", "LANGUAGES", "Language", "translate"]

Language = Literal["en", "pt"]

#: Flag first, because the control shows flags rather than words.
LANGUAGES: dict[Language, str] = {"en": "🇺🇸", "pt": "🇧🇷"}

DEFAULT_LANGUAGE: Language = "en"

_TEXT: dict[str, dict[Language, str]] = {
    # ---------------------------------------------------------- chrome
    "app.title": {"en": "Signal Integrity Toolkit", "pt": "Signal Integrity Toolkit"},
    "app.intro": {
        "en": "Analyse Touchstone files: S-parameters, return and insertion loss, "
        "group delay, mixed-mode conversion, and comparison between networks.",
        "pt": "Analise arquivos Touchstone: parâmetros S, return loss e insertion "
        "loss, group delay, conversão mixed-mode e comparação entre redes.",
    },
    "app.empty": {
        "en": "Choose an example dataset or upload a Touchstone file in the sidebar to begin.",
        "pt": "Escolha um conjunto de exemplo ou carregue um arquivo Touchstone na "
        "barra lateral para começar.",
    },
    "app.refresh": {"en": "Refresh", "pt": "Atualizar"},
    "app.refresh_help": {
        "en": "Reload the files from disk and redraw everything. Use it if the page looks stale.",
        "pt": "Recarrega os arquivos do disco e redesenha tudo. Use se a página "
        "parecer desatualizada.",
    },
    "app.language_help": {
        "en": "Interface language. Engineering terms stay in English, as they are "
        "written in practice.",
        "pt": "Idioma da interface. Os termos de engenharia permanecem em inglês, "
        "como são escritos na prática.",
    },
    "app.conventions": {
        "en": "Return loss and insertion loss are **positive** for a passive device, "
        "so a larger return loss is a better match. Insertion loss includes mismatch "
        "loss, not only dissipation. Group delay is -(1/2π)·dφ/df. Frequencies are "
        "read in hertz whatever unit the file declares.",
        "pt": "Return loss e insertion loss são **positivos** para um dispositivo "
        "passivo, então um return loss maior significa casamento melhor. O insertion "
        "loss inclui mismatch loss, não apenas dissipação. Group delay é "
        "-(1/2π)·dφ/df. As frequências são lidas em hertz, qualquer que seja a "
        "unidade declarada no arquivo.",
    },
    # ---------------------------------------------------------- sidebar
    "sidebar.samples": {"en": "Example datasets", "pt": "Conjuntos de exemplo"},
    "sidebar.samples_help": {
        "en": "Synthetic files shipped with the project, so the tool is usable "
        "straight away. Their assumptions are documented in 01_datasets.md.",
        "pt": "Arquivos sintéticos que acompanham o projeto, para o uso imediato da "
        "ferramenta. As premissas estão documentadas em 01_datasets.md.",
    },
    "sidebar.samples_missing": {
        "en": "Example datasets are not available in this installation.",
        "pt": "Os conjuntos de exemplo não estão disponíveis nesta instalação.",
    },
    "sidebar.upload": {"en": "Touchstone files", "pt": "Arquivos Touchstone"},
    "sidebar.upload_help": {
        "en": "The file extension declares the port count, so keep the original name.",
        "pt": "A extensão declara o número de portas, então mantenha o nome original.",
    },
    "sidebar.loaded": {"en": "Loaded", "pt": "Carregados"},
    "sidebar.chart_size": {"en": "Chart size", "pt": "Tamanho do gráfico"},
    "sidebar.height": {"en": "Height", "pt": "Altura"},
    "sidebar.height_exact": {"en": "Set height exactly", "pt": "Definir altura exata"},
    "sidebar.height_px": {"en": "Height in pixels", "pt": "Altura em pixels"},
    "sidebar.width": {"en": "Width", "pt": "Largura"},
    # ---------------------------------------------------------- tabs
    "tab.analyze": {"en": "Analyze", "pt": "Analisar"},
    "tab.compare": {"en": "Compare", "pt": "Comparar"},
    # ---------------------------------------------------------- controls
    "control.file": {"en": "File", "pt": "Arquivo"},
    "control.band": {"en": "Frequency band (GHz)", "pt": "Faixa de frequência (GHz)"},
    "control.band_help": {
        "en": "Narrows the analysis, not just the plot, so any worst case quoted "
        "below is the worst case inside this band.",
        "pt": "Restringe a análise, não apenas o gráfico, de modo que qualquer pior "
        "caso citado abaixo é o pior caso dentro desta faixa.",
    },
    "control.chart": {"en": "Chart", "pt": "Gráfico"},
    "control.magnitude": {"en": "Magnitude", "pt": "Magnitude"},
    "control.phase": {"en": "Phase", "pt": "Fase"},
    "control.group_delay": {"en": "Group delay", "pt": "Group delay"},
    "control.as_loss": {"en": "Plot as positive loss", "pt": "Plotar como perda positiva"},
    "control.unwrap": {"en": "Unwrap phase", "pt": "Desdobrar a fase"},
    "control.pairs": {"en": "Differential pairs", "pt": "Pares diferenciais"},
    "control.pairs_help": {
        "en": "Which single-ended ports form each pair. This cannot be inferred from "
        "the file: a wrong pairing does not raise, it returns a well-behaved and "
        "incorrect answer.",
        "pt": "Quais portas single-ended formam cada par. Isso não pode ser inferido "
        "do arquivo: um pareamento errado não gera erro, devolve uma resposta bem "
        "comportada e incorreta.",
    },
    "control.reflection": {"en": "Reflection", "pt": "Reflexão"},
    "control.transmission": {"en": "Transmission", "pt": "Transmissão"},
    "control.mixed_mode": {"en": "Mixed-mode", "pt": "Mixed-mode"},
    "control.pick_one": {
        "en": "Tick at least one parameter on the left to plot it.",
        "pt": "Marque ao menos um parâmetro à esquerda para plotá-lo.",
    },
    "sets.strip": {"en": "Comparison", "pt": "Comparação"},
    "sets.add": {"en": "+ New", "pt": "+ Nova"},
    "sets.add_help": {
        "en": "Hold another comparison alongside this one, with its own files and parameters.",
        "pt": "Mantenha outra comparação ao lado desta, com seus próprios arquivos e parâmetros.",
    },
    "sets.delete": {"en": "Delete", "pt": "Excluir"},
    "sets.delete_help": {
        "en": "Remove the comparison shown. The last one cannot be removed.",
        "pt": "Remove a comparação exibida. A última não pode ser removida.",
    },
    "sets.rename": {"en": "Name", "pt": "Nome"},
    "sets.default_name": {"en": "Comparison", "pt": "Comparação"},
    # ---------------------------------------------------------- compare
    "compare.need_two_files": {
        "en": "Load at least two files to compare them.",
        "pt": "Carregue ao menos dois arquivos para compará-los.",
    },
    "compare.choose_two": {
        "en": "Choose at least two files.",
        "pt": "Escolha ao menos dois arquivos.",
    },
    "compare.files": {
        "en": "Files to compare (the first is the reference)",
        "pt": "Arquivos a comparar (o primeiro é a referência)",
    },
    "compare.interpolate": {
        "en": "Interpolate onto a shared axis",
        "pt": "Interpolar para um eixo comum",
    },
    "compare.interpolate_help": {
        "en": "Off by default. The overlay never needs it. Turn it on only to obtain "
        "a numeric difference where the files do not share frequencies, accepting "
        "that the points between the measured ones are then computed.",
        "pt": "Desligado por padrão. A sobreposição nunca precisa disso. Ligue apenas "
        "para obter uma diferença numérica onde os arquivos não compartilham "
        "frequências, aceitando que os pontos entre os medidos passam a ser "
        "calculados.",
    },
    "compare.resampled": {"en": "Resampled", "pt": "Reamostrado"},
    "compare.against": {"en": "Against reference", "pt": "Contra a referência"},
    "compare.worst": {"en": "Worst deviation (dB)", "pt": "Maior desvio (dB)"},
    "compare.rms": {"en": "RMS deviation (dB)", "pt": "Desvio RMS (dB)"},
    "compare.no_difference": {
        "en": "These files share no sampled frequency, so no difference between them "
        "is defined anywhere, and the difference panel is not shown. The overlay "
        "above is unaffected. Tick **Interpolate onto a shared axis** to obtain one.",
        "pt": "Estes arquivos não compartilham nenhuma frequência medida, então "
        "nenhuma diferença entre eles é definida, e o painel de diferença não é "
        "exibido. A sobreposição acima não é afetada. Marque **Interpolar para um "
        "eixo comum** para obter uma.",
    },
    "compare.table": {
        "en": "Table, with blanks where a file has no sample",
        "pt": "Tabela, com vazios onde um arquivo não tem amostra",
    },
    "compare.csv": {"en": "Comparison table (CSV)", "pt": "Tabela de comparação (CSV)"},
    "compare.csv_help": {
        "en": "One row per frequency any file sampled, with empty cells where that "
        "file has no sample.",
        "pt": "Uma linha por frequência medida por qualquer arquivo, com células "
        "vazias onde aquele arquivo não tem amostra.",
    },
    # ---------------------------------------------------------- exports
    "export.sparameters": {"en": "S-parameters (CSV)", "pt": "Parâmetros S (CSV)"},
    "export.summary": {"en": "Summary (JSON)", "pt": "Resumo (JSON)"},
    "export.report": {"en": "Full report (ZIP)", "pt": "Relatório completo (ZIP)"},
    "export.chart": {"en": "Chart (PNG)", "pt": "Gráfico (PNG)"},
    "export.same_as_cli": {
        "en": "These are the same writers `si-tool report` uses, so a file downloaded "
        "here is identical to one produced from the terminal.",
        "pt": "São os mesmos geradores usados por `si-tool report`, então um arquivo "
        "baixado aqui é idêntico a um produzido pelo terminal.",
    },
    # ---------------------------------------------------------- reading
    "reading.device": {"en": "Reading of this device", "pt": "Leitura deste dispositivo"},
    "reading.comparison": {
        "en": "Reading of this comparison",
        "pt": "Leitura desta comparação",
    },
    "reading.disclaimer": {
        "en": "Every sentence above is derived from the measured numbers beside it. "
        "Thresholds are working conventions, named where they are used, not an "
        "applied standard.",
        "pt": "Cada frase acima é derivada dos números medidos ao lado dela. Os "
        "limiares são convenções de trabalho, nomeadas onde são usadas, e não um "
        "padrão aplicado.",
    },
}


def translate(key: str, language: Language = DEFAULT_LANGUAGE) -> str:
    """Return the interface text for a key, falling back to English.

    Parameters
    ----------
    key
        Dotted key, grouped by where the text appears.
    language
        Which language to render in.

    Returns
    -------
    str
        The text, the English text if the language is missing, or the key
        itself if it is unknown. A gap should degrade into a usable interface,
        never into a blank one.
    """
    entry = _TEXT.get(key)
    if entry is None:
        return key
    return entry.get(language) or entry[DEFAULT_LANGUAGE]
