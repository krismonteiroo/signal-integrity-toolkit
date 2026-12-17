r"""Every word the interface says, in English and Portuguese.

Where this lives, and why
-------------------------
At the top of the package rather than inside ``gui``, because the written
reading of a device (:mod:`si_toolkit.core.interpret`) and the headline table
(:mod:`si_toolkit.report.summary`) are shown in the browser too, and ``core``
must not import from ``gui``. The dependency runs one way: ``core`` and
``report`` depend on this module, ``gui`` depends on it, and it depends on
nothing.

What gets translated and what does not
--------------------------------------
A deliberate line. The connecting prose is translated; the engineering
vocabulary is not. "Return loss", "insertion loss", "group delay" and "tan δ"
are written in English in Portuguese-language SI work, on Portuguese-language
datasheets and in Portuguese-language reports, and translating them would make
the interface harder to read for exactly the people who use it. The same goes
for parameter names: S21 is S21 in both languages.

Three things stay in English in both languages on purpose, and each for its
own reason:

* **Chart axis titles.** They are the engineering vocabulary above, and the
  same figures are written to PNG for reports.
* **Exported files.** ``summary.json``, the CSVs and anything ``si-tool``
  writes are machine- and archive-facing. A JSON key or a note that changes
  with the browser's language setting is a bug, not a feature, so the export
  path asks for the default language explicitly.
* **Exception messages.** They are raised by the core, asserted by the tests
  and printed by the command line.

Writing a sentence that needs a number
--------------------------------------
Values are substituted with :meth:`str.format`, so a template carries named
placeholders and the caller formats the numbers before passing them in::

    translate("obs.match.evidence", "pt", reflected="14.8")

Formatting the number at the call site rather than in the template keeps the
precision decisions in the module that knows the physics.

A missing key falls back to English rather than showing the key itself, so a
gap degrades into a usable interface instead of a broken one.
"""

from __future__ import annotations

from typing import Literal

__all__ = ["DEFAULT_LANGUAGE", "LANGUAGES", "Language", "translate"]

Language = Literal["en", "pt"]

#: Flag first, because the control shows flags rather than words.
LANGUAGES: dict[Language, str] = {"en": "🇺🇸", "pt": "🇧🇷"}

DEFAULT_LANGUAGE: Language = "en"

_TEXT: dict[str, dict[Language, str]] = {
    # ------------------------------------------------------------- chrome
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
    "app.version": {"en": "version {version}", "pt": "versão {version}"},
    # A sentence rather than a list of features. The list it replaced had
    # already gone stale - it never mentioned TDR - which is what a title
    # made of feature names always does.
    "app.tagline": {
        "en": "Read a Touchstone file the way an engineer would",
        "pt": "Leia um arquivo Touchstone como um engenheiro leria",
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
    # ------------------------------------------------------------ sidebar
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
    "sidebar.upload_hint": {
        "en": "Drop Touchstone files here, or click to choose",
        "pt": "Arraste arquivos Touchstone aqui, ou clique para escolher",
    },
    "sidebar.upload_help": {
        "en": "The file extension declares the port count, so keep the original name.",
        "pt": "A extensão declara o número de portas, então mantenha o nome original.",
    },
    "sidebar.loaded": {"en": "Loaded files", "pt": "Arquivos carregados"},
    "sidebar.loaded_empty": {
        "en": "No file loaded yet.",
        "pt": "Nenhum arquivo carregado ainda.",
    },
    "sidebar.unload": {"en": "Unload this file", "pt": "Descarregar este arquivo"},
    "sidebar.file_summary": {
        "en": "{ports} ports · {points} points · {start}-{stop} GHz · {z0} Ω",
        "pt": "{ports} portas · {points} pontos · {start}-{stop} GHz · {z0} Ω",
    },
    "sidebar.help": {"en": "Help and examples", "pt": "Ajuda e exemplos"},
    "sidebar.chart_size": {"en": "Chart size", "pt": "Tamanho do gráfico"},
    "sidebar.height": {"en": "Height", "pt": "Altura"},
    "sidebar.height_exact": {"en": "Set height exactly", "pt": "Definir altura exata"},
    "sidebar.height_px": {"en": "Height in pixels", "pt": "Altura em pixels"},
    "sidebar.width": {"en": "Width", "pt": "Largura"},
    # --------------------------------------------------------- chart size
    "size.compact": {"en": "Compact", "pt": "Compacto"},
    "size.normal": {"en": "Normal", "pt": "Normal"},
    "size.tall": {"en": "Tall", "pt": "Alto"},
    "size.very_tall": {"en": "Very tall", "pt": "Muito alto"},
    "size.full": {"en": "Full", "pt": "Total"},
    "size.wide": {"en": "Wide", "pt": "Larga"},
    "size.medium": {"en": "Medium", "pt": "Média"},
    # --------------------------------------------------------------- tabs
    "tab.analyze": {"en": "Analyze", "pt": "Analisar"},
    "tab.compare": {"en": "Compare", "pt": "Comparar"},
    # ----------------------------------------------------------- controls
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
    "control.tdr": {"en": "TDR (Z)", "pt": "TDR (Z)"},
    "control.as_loss": {"en": "Plot as positive loss", "pt": "Plotar como perda positiva"},
    "control.unwrap": {"en": "Unwrap phase", "pt": "Desdobrar a fase"},
    "control.pairs": {"en": "Differential pairs", "pt": "Pares diferenciais"},
    "control.reflection": {"en": "Reflection", "pt": "Reflexão"},
    "control.transmission": {"en": "Transmission", "pt": "Transmissão"},
    "control.mixed_mode": {"en": "Mixed-mode", "pt": "Mixed-mode"},
    "sidebar.loading_one": {"en": "Reading {name}", "pt": "Lendo {name}"},
    "sidebar.loading_many": {
        "en": "Reading {count} files: {name}",
        "pt": "Lendo {count} arquivos: {name}",
    },
    "sidebar.loading_note": {
        "en": "Large files take a few seconds to parse.",
        "pt": "Arquivos grandes levam alguns segundos para serem lidos.",
    },
    "saved.heading": {"en": "Analyses", "pt": "Análises"},
    "saved.name": {"en": "Name this analysis", "pt": "Nomeie esta análise"},
    "saved.save": {"en": "Save", "pt": "Salvar"},
    "saved.none": {"en": "Nothing saved yet.", "pt": "Nada salvo ainda."},
    "saved.open": {"en": "Open", "pt": "Abrir"},
    "saved.delete": {"en": "Delete", "pt": "Excluir"},
    "saved.stored": {"en": "Saved as “{name}”.", "pt": "Salva como “{name}”."},
    "saved.opened": {"en": "Opened “{name}”.", "pt": "Aberta: “{name}”."},
    "saved.needs_name": {
        "en": "Give the analysis a name first.",
        "pt": "Dê um nome à análise primeiro.",
    },
    "saved.needs_files": {
        "en": "Open a file before saving.",
        "pt": "Abra um arquivo antes de salvar.",
    },
    "saved.missing": {
        "en": "{count} file(s) could not be found and were left out: {names}",
        "pt": "{count} arquivo(s) não foram encontrados e ficaram de fora: {names}",
    },
    "saved.previous": {
        "en": "An unsaved session from last time is still here.",
        "pt": "Há uma sessão não salva da última vez.",
    },
    "saved.resume": {"en": "Resume it", "pt": "Retomar"},
    "saved.dismiss": {"en": "Dismiss", "pt": "Dispensar"},
    "saved.cache": {"en": "Cached measurements: {size}", "pt": "Medições em cache: {size}"},
    "saved.clear_cache": {"en": "Clear cache", "pt": "Limpar cache"},
    "saved.cache_cleared": {"en": "Freed {size}.", "pt": "Liberados {size}."},
    "saved.where": {
        "en": "Saved analyses and cached measurements live outside this project, "
        "in your user folder.",
        "pt": "As análises salvas e as medições em cache ficam fora deste projeto, "
        "na sua pasta de usuário.",
    },
    "params.all": {"en": "All", "pt": "Todas"},
    "params.plotting": {"en": "Plotting ({count}):", "pt": "Plotando ({count}):"},
    "params.none": {"en": "Nothing selected.", "pt": "Nada selecionado."},
    "params.reflection": {"en": "Reflection", "pt": "Reflexão"},
    "params.from_port_one": {"en": "From port 1", "pt": "Da porta 1"},
    "params.clear": {"en": "Clear", "pt": "Limpar"},
    "params.matrix_hint": {
        "en": "Cell (m, n) plots Smn; the diagonal is the reflections. The buttons "
        "take a whole row or column at once.",
        "pt": "A célula (m, n) plota Smn; a diagonal são as reflexões. Os botões "
        "pegam uma linha ou coluna inteira de uma vez.",
    },
    "control.pick_one": {
        "en": "Tick at least one parameter on the left to plot it.",
        "pt": "Marque ao menos um parâmetro à esquerda para plotá-lo.",
    },
    "control.points": {"en": "{label} — {points} points", "pt": "{label} — {points} pontos"},
    "control.params_capped": {
        "en": "This network has {ports} ports, so only its reflections, the paths "
        "driven from port 1 and the first pair's mixed-mode parameters are offered "
        "here. The full matrix is in the S-parameters CSV download.",
        "pt": "Esta rede tem {ports} portas, então apenas as reflexões, os caminhos "
        "excitados pela porta 1 e os parâmetros mixed-mode do primeiro par são "
        "oferecidos aqui. A matriz completa está no download de parâmetros S em CSV.",
    },
    # ----------------------------------------------------------------- tdr
    "tdr.parameter": {"en": "Parameter", "pt": "Parâmetro"},
    "tdr.window": {"en": "Window", "pt": "Janela"},
    "tdr.beta": {"en": "Kaiser β", "pt": "Kaiser β"},
    "tdr.gate": {"en": "Gate", "pt": "Gate"},
    "tdr.gate_off": {"en": "off", "pt": "desligado"},
    "tdr.gate_reject": {"en": "reject inside", "pt": "rejeitar dentro"},
    "tdr.gate_keep": {"en": "keep inside", "pt": "manter dentro"},
    "tdr.gate_start": {"en": "Gate start (mm)", "pt": "Início do gate (mm)"},
    "tdr.gate_stop": {"en": "Gate stop (mm)", "pt": "Fim do gate (mm)"},
    "tdr.rolloff": {"en": "Edge roll-off (ps)", "pt": "Suavização da borda (ps)"},
    "tdr.resample": {
        "en": "Resample onto the harmonic grid",
        "pt": "Reamostrar para a grade harmônica",
    },
    "tdr.resample_hint": {
        "en": "Real VNA sweeps usually start off the k·Δf grid the transform "
        "needs. Tick **Resample onto the harmonic grid** to interpolate onto it, "
        "accepting that the points between the measured ones are then computed.",
        "pt": "Varreduras reais de VNA normalmente começam fora da grade k·Δf que "
        "a transformada exige. Marque **Reamostrar para a grade harmônica** para "
        "interpolar sobre ela, aceitando que os pontos entre os medidos passam a "
        "ser calculados.",
    },
    "tdr.resampled_note": {
        "en": "Resampled onto the harmonic grid: the points between the measured "
        "ones are computed, not measured.",
        "pt": "Reamostrado para a grade harmônica: os pontos entre os medidos são "
        "calculados, não medidos.",
    },
    "tdr.raw": {"en": "raw", "pt": "bruto"},
    "tdr.gated": {"en": "gated", "pt": "gateado"},
    "tdr.caption": {
        "en": "Window {window}{beta} · DC Γ synthesised as {dc} over the lowest "
        "{span}% of the band · resolution ≈ {resolution} mm · alias-free range "
        "≈ {range} m (both at εeff {eps}, from the Geometry card)",
        "pt": "Janela {window}{beta} · Γ em DC sintetizado como {dc} sobre os "
        "{span}% mais baixos da banda · resolução ≈ {resolution} mm · alcance sem "
        "alias ≈ {range} m (ambos com εeff {eps}, do cartão de Geometria)",
    },
    "tdr.steps": {
        "en": "Largest impedance steps: {steps}",
        "pt": "Maiores degraus de impedância: {steps}",
    },
    "tdr.gate_note": {
        "en": "A gate removes a reflection; it does not undo the masking that "
        "reflection causes further along the line. Raw and gated are drawn "
        "together because a gate is an edit of the data.",
        "pt": "Um gate remove uma reflexão; ele não desfaz o mascaramento que essa "
        "reflexão causa adiante na linha. Bruto e gateado são desenhados juntos "
        "porque um gate é uma edição do dado.",
    },
    # ----------------------------------------------------------- geometry
    "geometry.heading": {"en": "Geometry", "pt": "Geometria"},
    "geometry.measured": {
        "en": "Measured on {path}: {delay} ps",
        "pt": "Medido em {path}: {delay} ps",
    },
    "geometry.delay_field": {"en": "Group delay (ps)", "pt": "Group delay (ps)"},
    "geometry.pin": {
        "en": "Hold this variable fixed. One relation binds the three, so one is "
        "pinned and editing either other recomputes the third.",
        "pt": "Mantenha esta variável fixa. Uma relação liga as três, então uma fica "
        "fixa e editar qualquer outra recalcula a terceira.",
    },
    "geometry.eps": {"en": "Effective permittivity", "pt": "Permissividade efetiva"},
    "geometry.length": {"en": "Length (mm)", "pt": "Comprimento (mm)"},
    "geometry.relation": {
        "en": "Pin one variable (the check), edit another, and the third follows.",
        "pt": "Fixe uma variável (o check), edite outra, e a terceira acompanha.",
    },
    "geometry.assumption": {
        "en": "Assumes a uniform line; any launch or connector delay is counted as "
        "though it were line, which reads long.",
        "pt": "Assume uma linha uniforme; qualquer atraso de lançamento ou de "
        "conector é contado como se fosse linha, o que aumenta o valor.",
    },
    "geometry.unavailable": {
        "en": "No usable propagation delay on this path, so there is no geometry to read from it.",
        "pt": "Sem atraso de propagação utilizável neste caminho, então não há "
        "geometria a ler dele.",
    },
    # ---------------------------------------------------- comparison sets
    "sets.strip": {"en": "Comparison", "pt": "Comparação"},
    "sets.add": {"en": "+", "pt": "+"},
    "sets.add_help": {
        "en": "Hold another comparison alongside this one, with its own files and parameters.",
        "pt": "Mantenha outra comparação ao lado desta, com seus próprios arquivos e parâmetros.",
    },
    "sets.close": {"en": "✕", "pt": "✕"},
    "sets.close_help": {
        "en": "Close this comparison. The last one cannot be closed.",
        "pt": "Fecha esta comparação. A última não pode ser fechada.",
    },
    "sets.default_name": {"en": "Comparison", "pt": "Comparação"},
    # ------------------------------------------------------------ compare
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
    "compare.mode": {"en": "View", "pt": "Visualização"},
    "compare.pick_reflection": {
        "en": "TDR reads a reflection: tick a reflection parameter (S11, S22, Sdd11...) above.",
        "pt": "O TDR lê uma reflexão: marque um parâmetro de reflexão (S11, S22, Sdd11...) acima.",
    },
    "compare.tdr_window_line": {
        "en": "Window {window}{beta} · distance at εeff {eps} (Geometry card)",
        "pt": "Janela {window}{beta} · distância com εeff {eps} (cartão de Geometria)",
    },
    "compare.tdr_file_line": {
        "en": "{label}: DC Γ {dc} · resolution ≈ {res} mm · alias-free ≈ {rng} m{resampled}",
        "pt": "{label}: Γ DC {dc} · resolução ≈ {res} mm · alcance ≈ {rng} m{resampled}",
    },
    "compare.tdr_resampled_mark": {
        "en": " · resampled (computed points)",
        "pt": " · reamostrado (pontos calculados)",
    },
    "compare.already_shared": {
        "en": "These files already sample the same frequencies, so there is nothing "
        "to interpolate and the chart is unchanged. The option matters only when "
        "the sweeps differ.",
        "pt": "Estes arquivos já medem as mesmas frequências, então não há o que "
        "interpolar e o gráfico não muda. A opção só importa quando as varreduras "
        "são diferentes.",
    },
    "compare.interpolated": {
        "en": "Resampled onto a shared axis: {method}. The points between the "
        "measured ones are computed, not measured.",
        "pt": "Reamostrado para um eixo comum: {method}. Os pontos entre os medidos "
        "são calculados, não medidos.",
    },
    "compare.parameter": {"en": "Parameter", "pt": "Parâmetro"},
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
    "compare.download_for": {
        "en": "Parameter to download",
        "pt": "Parâmetro para baixar",
    },
    "compare.csv_help": {
        "en": "One row per frequency any file sampled, with empty cells where that "
        "file has no sample.",
        "pt": "Uma linha por frequência medida por qualquer arquivo, com células "
        "vazias onde aquele arquivo não tem amostra.",
    },
    # ------------------------------------------------------------ exports
    "export.heading": {"en": "Downloads", "pt": "Downloads"},
    "export.sparameters": {"en": "S-parameters (CSV)", "pt": "Parâmetros S (CSV)"},
    "export.summary": {"en": "Summary (JSON)", "pt": "Resumo (JSON)"},
    "export.report": {"en": "Full report (ZIP)", "pt": "Relatório completo (ZIP)"},
    "export.chart": {"en": "Chart (PNG)", "pt": "Gráfico (PNG)"},
    "export.same_as_cli": {
        "en": "These are the same writers `si-tool report` uses, so a file downloaded "
        "here is identical to one produced from the terminal. Their contents are "
        "written in English whatever language the page is in, so an exported file "
        "reads the same wherever it ends up.",
        "pt": "São os mesmos geradores usados por `si-tool report`, então um arquivo "
        "baixado aqui é idêntico a um produzido pelo terminal. O conteúdo é escrito "
        "em inglês qualquer que seja o idioma da página, para que um arquivo "
        "exportado se leia igual onde quer que ele chegue.",
    },
    # ------------------------------------------------------ the file list
    "table.label": {"en": "Label", "pt": "Rótulo"},
    "table.ports": {"en": "Ports", "pt": "Portas"},
    "table.points": {"en": "Points", "pt": "Pontos"},
    "table.start": {"en": "Start", "pt": "Início"},
    "table.stop": {"en": "Stop", "pt": "Fim"},
    "table.spacing": {"en": "Spacing", "pt": "Espaçamento"},
    "table.z0": {"en": "Z0", "pt": "Z0"},
    "table.uniform": {"en": "uniform", "pt": "uniforme"},
    "table.non_uniform": {"en": "non-uniform", "pt": "não uniforme"},
    # ------------------------------------------------ the headline table
    "summary.heading": {"en": "Worst cases", "pt": "Piores casos"},
    "summary.quantity": {"en": "Quantity", "pt": "Grandeza"},
    "summary.value": {"en": "Value", "pt": "Valor"},
    "summary.file": {"en": "File", "pt": "Arquivo"},
    "summary.ports": {"en": "Ports", "pt": "Portas"},
    "summary.sweep": {"en": "Sweep", "pt": "Varredura"},
    "summary.sweep_value": {
        "en": "{start} to {stop} GHz, {points} points{qualifier}",
        "pt": "{start} a {stop} GHz, {points} pontos{qualifier}",
    },
    "summary.sweep_non_uniform": {"en": ", non-uniform", "pt": ", não uniforme"},
    "summary.reference_impedance": {
        "en": "Reference impedance",
        "pt": "Impedância de referência",
    },
    "summary.ohm": {"en": "{value} ohm", "pt": "{value} ohm"},
    "summary.worst_return_loss": {
        "en": "Worst return loss, port {port}",
        "pt": "Pior return loss, porta {port}",
    },
    "summary.return_loss_value": {
        "en": "{value} dB at {at_ghz} GHz",
        "pt": "{value} dB em {at_ghz} GHz",
    },
    "summary.no_reflection": {
        "en": "no reflection at all (S-parameter is identically zero)",
        "pt": "nenhuma reflexão (o parâmetro S é identicamente zero)",
    },
    "summary.insertion_loss_at": {
        "en": "Insertion loss at {stop_ghz} GHz, {name}",
        "pt": "Insertion loss em {stop_ghz} GHz, {name}",
    },
    "summary.group_delay": {"en": "Group delay, {name}", "pt": "Group delay, {name}"},
    "summary.delay_value": {
        "en": "{mean} ps mean, {ripple} ps ripple",
        "pt": "{mean} ps de média, {ripple} ps de ripple",
    },
    "summary.delay_strong": {
        "en": " ({ripple} ps where |{name}| > {threshold} dB)",
        "pt": " ({ripple} ps onde |{name}| > {threshold} dB)",
    },
    "summary.not_computed": {"en": "not computed", "pt": "não calculado"},
    "summary.note_non_uniform": {
        "en": "the frequency sweep is not uniformly spaced; group delay handles this "
        "correctly, but any future FFT-based analysis would not",
        "pt": "a varredura de frequência não tem espaçamento uniforme; o group delay "
        "trata isso corretamente, mas uma análise futura baseada em FFT não trataria",
    },
    "summary.note_many_ports": {
        "en": "the network has {ports} ports, so only the paths driven from port 1 "
        "are reported; the full matrix is in the CSV export",
        "pt": "a rede tem {ports} portas, então apenas os caminhos excitados pela "
        "porta 1 são reportados; a matriz completa está na exportação em CSV",
    },
    # ------------------------------------------------------------- about
    "about.heading": {"en": "About", "pt": "Sobre"},
    "about.author": {"en": "Developed by {author}.", "pt": "Desenvolvido por {author}."},
    "about.repository": {"en": "Source code", "pt": "Código-fonte"},
    "about.purpose": {
        "en": "A Touchstone analysis toolkit: S-parameters, return and insertion "
        "loss, group delay, mixed-mode conversion and comparison between networks. "
        "The same library backs the `si-tool` command line, so a figure read here "
        "and a figure written from a script are the same number.",
        "pt": "Uma ferramenta de análise de arquivos Touchstone: parâmetros S, "
        "return loss e insertion loss, group delay, conversão mixed-mode e "
        "comparação entre redes. A mesma biblioteca sustenta a linha de comando "
        "`si-tool`, então um valor lido aqui e um valor escrito por um script são "
        "o mesmo número.",
    },
    # ---------------------------------------------------- written reading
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
    # -------------------------------------------- what an observation is about
    "obs.topic.match": {"en": "Match", "pt": "Casamento"},
    "obs.topic.loss": {"en": "Loss", "pt": "Perda"},
    "obs.topic.loss_mechanism": {"en": "Loss mechanism", "pt": "Mecanismo de perda"},
    "obs.topic.resonance": {"en": "Resonance", "pt": "Ressonância"},
    "obs.topic.delay": {"en": "Delay", "pt": "Atraso"},
    "obs.topic.loss_normalized": {"en": "Loss, normalized", "pt": "Perda normalizada"},
    "obs.topic.usable_rate": {"en": "Usable rate", "pt": "Taxa de dados"},
    "obs.topic.loss_deviation": {
        "en": "Loss deviation",
        "pt": "Desvio do insertion loss",
    },
    "obs.topic.structure": {"en": "Structure", "pt": "Estrutura"},
    "obs.topic.comparability": {"en": "Comparability", "pt": "Comparabilidade"},
    "obs.topic.difference": {"en": "Difference", "pt": "Diferença"},
    "obs.topic.file_quality": {"en": "File quality", "pt": "Qualidade do arquivo"},
    # ------------------------------------------------------- the match
    "obs.match.band.good": {
        "en": "a well-matched port by the usual interconnect convention",
        "pt": "uma porta bem casada pela convenção usual de interconexão",
    },
    "obs.match.band.acceptable": {
        "en": "acceptable for many links, marginal for a demanding one",
        "pt": "aceitável para muitos links, marginal para um exigente",
    },
    "obs.match.band.visible": {
        "en": "a visible discontinuity; worth locating",
        "pt": "uma descontinuidade visível; convém localizá-la",
    },
    "obs.match.band.severe": {
        "en": "a severe mismatch: more than a tenth of the power comes back",
        "pt": "um descasamento severo: mais de um décimo da potência retorna",
    },
    "obs.match.zero.finding": {
        "en": "The port does not reflect at all: S11 is identically zero.",
        "pt": "A porta não apresenta reflexão alguma: S11 é identicamente zero.",
    },
    "obs.match.zero.evidence": {
        "en": "Return loss sits on the dB floor, which means an exact zero rather "
        "than a very good match.",
        "pt": "O return loss está no piso de dB, o que significa um zero exato e não "
        "um casamento muito bom.",
    },
    "obs.match.zero.basis": {
        "en": "A floor is applied before the logarithm so an exact zero stays finite; "
        "it is not a measurement.",
        "pt": "Um piso é aplicado antes do logaritmo para que um zero exato continue "
        "finito; não é uma medição.",
    },
    "obs.match.finding": {
        "en": "Worst return loss is {worst} dB at {at_ghz} GHz, {meaning}.",
        "pt": "O pior return loss é {worst} dB em {at_ghz} GHz, {meaning}.",
    },
    "obs.match.evidence": {
        "en": "{reflected}% of the incident power is reflected there.",
        "pt": "{reflected}% da potência incidente é refletida nesse ponto.",
    },
    "obs.match.basis": {
        "en": "Return loss as the match figure of merit; the 20/15/10 dB bands are a "
        "working interconnect convention, not an applied standard.",
        "pt": "O return loss como figura de mérito do casamento; as faixas de "
        "20/15/10 dB são uma convenção de trabalho em interconexão, não um padrão "
        "aplicado.",
    },
    # --------------------------------------------------------- the loss
    "obs.loss.finding": {
        "en": "Insertion loss on {name} reaches {stop_db} dB at {stop_ghz} GHz.",
        "pt": "O insertion loss em {name} atinge {stop_db} dB em {stop_ghz} GHz.",
    },
    "obs.loss.evidence": {
        "en": "{start_db} dB at {start_ghz} GHz, rising to {stop_db} dB.",
        "pt": "{start_db} dB em {start_ghz} GHz, subindo até {stop_db} dB.",
    },
    "obs.loss.basis": {
        "en": "Insertion loss as -20log10|Smn|, which includes mismatch loss.",
        "pt": "Insertion loss como -20log10|Smn|, que inclui o mismatch loss.",
    },
    "obs.lossless.finding": {
        "en": "Essentially none of that loss is dissipation: the device is lossless "
        "and what is missing was reflected.",
        "pt": "Praticamente nenhuma parcela dessa perda é dissipativa: o dispositivo é "
        "sem perdas e o que falta foi refletido.",
    },
    "obs.lossless.evidence": {
        "en": "Mismatch loss accounts for {mismatch} dB of the {total} dB.",
        "pt": "O mismatch loss responde por {mismatch} dB dos {total} dB.",
    },
    "obs.lossless.basis": {
        "en": "|S11|^2 + |S21|^2 = 1 for a lossless two-port (Pozar ch. 4).",
        "pt": "|S11|^2 + |S21|^2 = 1 para um dispositivo de duas portas sem perdas (Pozar cap. 4).",
    },
    "obs.mismatch.finding": {
        "en": "Of the {total} dB, about {mismatch} dB is mismatch and {dissipated} dB "
        "is dissipated.",
        "pt": "Dos {total} dB, cerca de {mismatch} dB são de descasamento e "
        "{dissipated} dB são dissipados.",
    },
    "obs.mismatch.evidence": {
        "en": "Mismatch loss -10log10(1-|S11|^2) = {mismatch} dB at the top of the band.",
        "pt": "Mismatch loss -10log10(1-|S11|^2) = {mismatch} dB no topo da faixa.",
    },
    "obs.mismatch.basis": {
        "en": "Separating reflection from dissipation (Pozar ch. 4).",
        "pt": "Separando reflexão de dissipação (Pozar cap. 4).",
    },
    # ----------------------------------------------------- the resonance
    "obs.null.finding": {
        "en": "Transmission collapses at {at_ghz} GHz, {depth} dB below the rest of "
        "the band: the structure resonates there.",
        "pt": "A transmissão colapsa em {at_ghz} GHz, {depth} dB abaixo do resto da "
        "faixa: a estrutura ressoa nessa frequência.",
    },
    "obs.null.evidence": {
        "en": "|{name}| reaches {value} dB at {at_ghz} GHz against a median of {median} dB.",
        "pt": "|{name}| atinge {value} dB em {at_ghz} GHz contra uma mediana de {median} dB.",
    },
    "obs.null.basis": {
        "en": "A dip more than {depth} dB below the median counts as a null. Phase, "
        "and so group delay, carries no information there.",
        "pt": "Uma queda de mais de {depth} dB abaixo da mediana conta como um null. "
        "A fase, e portanto o group delay, não carrega informação ali.",
    },
    # ----------------------------------------- conductor and dielectric
    "obs.split.conductor": {"en": "conductor", "pt": "condutor"},
    "obs.split.dielectric": {"en": "dielectric", "pt": "dielétrico"},
    "obs.split.nofit.finding": {
        "en": "{name} does not follow the loss shape of a uniform line, so the "
        "conductor and dielectric split is not meaningful here.",
        "pt": "{name} não segue a forma de perda de uma linha uniforme, então a "
        "separação entre perda no condutor e perda no dielétrico não é "
        "significativa aqui.",
    },
    "obs.split.nofit.evidence_none": {
        "en": "A a*sqrt(f) + b*f fit explains none of the variation.",
        "pt": "Um ajuste a*sqrt(f) + b*f não explica nada da variação.",
    },
    "obs.split.nofit.evidence_some": {
        "en": "A a*sqrt(f) + b*f fit explains only {quality}% of the variation.",
        "pt": "Um ajuste a*sqrt(f) + b*f explica apenas {quality}% da variação.",
    },
    "obs.split.nofit.basis": {
        "en": "Two-term loss model (Hall & Heck ch. 5); reported only above "
        "{minimum}% fit quality.",
        "pt": "Modelo de perda de dois termos (Hall & Heck cap. 5); reportado apenas "
        "acima de {minimum}% de qualidade de ajuste.",
    },
    "obs.split.lopsided.finding": {
        "en": "The loss is consistent with {alone} loss alone over this band, though "
        "a small contribution from the other mechanism could not be distinguished "
        "from it.",
        "pt": "A perda é compatível somente com perda no {alone} nesta faixa, embora "
        "uma pequena contribuição do outro mecanismo não possa ser distinguida dela.",
    },
    "obs.split.lopsided.evidence": {
        "en": "Fit of a*sqrt(f) + b*f explains {quality}% of the variation and puts "
        "{share}% on the {alone} term.",
        "pt": "O ajuste de a*sqrt(f) + b*f explica {quality}% da variação e coloca "
        "{share}% no termo do {alone}.",
    },
    "obs.split.lopsided.basis": {
        "en": "sqrt(f) and f are strongly correlated over a finite band, so a split "
        "this lopsided is not evidence that the smaller term is absent.",
        "pt": "sqrt(f) e f são fortemente correlacionados em uma faixa finita, então "
        "uma divisão tão desigual não é evidência de que o termo menor esteja ausente.",
    },
    "obs.split.finding": {
        "en": "The loss is {dominant}-dominated at the top of the band: {conductor} "
        "dB from the conductor and {dielectric} dB from the dielectric.{where}",
        "pt": "A perda é dominada pelo {dominant} no topo da faixa: {conductor} dB do "
        "condutor e {dielectric} dB do dielétrico.{where}",
    },
    "obs.split.where": {
        "en": " The two contribute equally at {crossover} GHz.",
        "pt": " As duas contribuições se igualam em {crossover} GHz.",
    },
    "obs.split.evidence": {
        "en": "Fit of a*sqrt(f) + b*f explains {quality}% of the variation; conductor "
        "takes {share}% of the total.",
        "pt": "O ajuste de a*sqrt(f) + b*f explica {quality}% da variação; o condutor "
        "responde por {share}% do total.",
    },
    "obs.split.basis": {
        "en": "Skin-effect loss rises as sqrt(f) and dielectric loss linearly "
        "(Hall & Heck ch. 5; Bogatin ch. 9).",
        "pt": "A perda por efeito pelicular cresce com sqrt(f) e a perda no "
        "dielétrico cresce linearmente (Hall & Heck cap. 5; Bogatin cap. 9).",
    },
    # -------------------------------------------------------- the delay
    "obs.delay.flat": {
        "en": "Group delay is flat at {mean} ps, so the path is non-dispersive over this band.",
        "pt": "O group delay é plano em {mean} ps, então o caminho é não dispersivo nesta faixa.",
    },
    "obs.delay.null_dominated": {
        "en": "Group delay varies by {ripple} ps, but that is dominated by "
        "frequencies where there is no signal to measure a phase from. Where the "
        "magnitude is usable it varies by {strong} ps.",
        "pt": "O group delay varia {ripple} ps, mas isso é dominado por frequências "
        "onde não há sinal do qual extrair fase. Onde a magnitude é utilizável, "
        "ele varia {strong} ps.",
    },
    "obs.delay.dispersive": {
        "en": "Group delay averages {mean} ps and varies by {ripple} ps, so the path "
        "is dispersive: different frequencies arrive at different times.",
        "pt": "O group delay tem média de {mean} ps e varia {ripple} ps, então o "
        "caminho é dispersivo: frequências diferentes chegam em tempos diferentes.",
    },
    "obs.delay.evidence": {
        "en": "Mean {mean} ps, peak-to-peak {ripple} ps.",
        "pt": "Média de {mean} ps, {ripple} ps de pico a pico.",
    },
    "obs.delay.basis": {
        "en": "Group delay as -(1/2pi) dphase/df (Pozar ch. 4); flatness judged "
        "against {fraction}% of the mean.",
        "pt": "Group delay como -(1/2pi) dfase/df (Pozar cap. 4); a planicidade é "
        "julgada contra {fraction}% da média.",
    },
    # ---------------------------------------------------- the ripple
    "obs.ripple.finding": {
        "en": "The reflection repeats every {period} GHz, which means two "
        "discontinuities {round_trip} ps apart round trip.",
        "pt": "A reflexão se repete a cada {period} GHz, o que significa duas "
        "descontinuidades separadas por {round_trip} ps de ida e volta.",
    },
    "obs.ripple.evidence": {
        "en": "Period {period} GHz; round trip = 1 / period.",
        "pt": "Período de {period} GHz; ida e volta = 1 / período.",
    },
    "obs.ripple.basis": {
        "en": "Periodic interference between two reflections; the time follows "
        "without assuming a propagation velocity.",
        "pt": "Interferência periódica entre duas reflexões; o tempo decorre daí sem "
        "supor uma velocidade de propagação.",
    },
    # --------------------------------------------------- the comparison
    "obs.incomparable.finding": {
        "en": "These files share no sampled frequency, so they can be overlaid but not subtracted.",
        "pt": "Estes arquivos não compartilham nenhuma frequência medida, então podem "
        "ser sobrepostos mas não subtraídos.",
    },
    "obs.incomparable.evidence": {
        "en": "The difference is defined at 0 of {points} frequencies.",
        "pt": "A diferença está definida em 0 de {points} frequências.",
    },
    "obs.incomparable.basis": {
        "en": "A difference needs both curves to have a value at the same frequency; "
        "interpolation would supply one at the cost of inventing the points between "
        "those measured.",
        "pt": "Uma diferença exige que as duas curvas tenham valor na mesma "
        "frequência; a interpolação forneceria uma ao custo de inventar os pontos "
        "entre os medidos.",
    },
    "obs.difference.weaker": {"en": "weaker", "pt": "mais fraco"},
    "obs.difference.stronger": {"en": "stronger", "pt": "mais forte"},
    "obs.difference.trend_widens": {
        "en": "and the gap widens with frequency, the signature of a loss difference",
        "pt": "e a diferença aumenta com a frequência, a assinatura de uma diferença de perda",
    },
    "obs.difference.trend_none": {
        "en": "with no consistent trend across the band",
        "pt": "sem tendência consistente ao longo da faixa",
    },
    "obs.difference.finding": {
        "en": "'{label}' is on average {mean} dB {direction} than '{reference}' {trend}.",
        "pt": "'{label}' é em média {mean} dB {direction} que '{reference}' {trend}.",
    },
    "obs.difference.evidence": {
        "en": "Largest deviation {worst} dB at {at_ghz} GHz, over {points} shared "
        "frequencies; trend {slope} dB/GHz.",
        "pt": "Maior desvio de {worst} dB em {at_ghz} GHz, sobre {points} frequências "
        "compartilhadas; tendência de {slope} dB/GHz.",
    },
    "obs.difference.basis": {
        "en": "Difference of the two magnitudes in dB, at frequencies both files sampled.",
        "pt": "Diferença das duas magnitudes em dB, nas frequências medidas por ambos os arquivos.",
    },
    # ------------------------------------------ is the file trustworthy
    "obs.passivity.finding": {
        "en": "The data is not passive at {offending} of {total} points: it delivers "
        "up to {excess}% more power than it receives, worst at {at_ghz} GHz.",
        "pt": "Os dados não são passivos em {offending} de {total} pontos: eles "
        "entregam até {excess}% mais potência do que recebem, pior em {at_ghz} GHz.",
    },
    "obs.passivity.evidence": {
        "en": "Largest singular value of S is {worst}, where a passive network cannot exceed 1.",
        "pt": "O maior valor singular de S é {worst}, sendo que uma rede passiva não "
        "pode passar de 1.",
    },
    "obs.passivity.basis": {
        "en": "Passivity as a quality check on measured or de-embedded data (IEEE Std "
        "370-2020). Reading the frequency domain is unaffected; a time-domain "
        "simulation built on it can be unstable.",
        "pt": "Passividade como verificação de qualidade de dados medidos ou "
        "de-embedded (IEEE Std 370-2020). A leitura no domínio da frequência não é "
        "afetada; uma simulação no domínio do tempo baseada nela pode ser instável.",
    },
    "obs.reciprocity.finding": {
        "en": "Transmission differs between the two directions by up to {worst} in "
        "linear magnitude, worst at {at_ghz} GHz, which a passive structure cannot do.",
        "pt": "A transmissão difere entre os dois sentidos em até {worst} em "
        "magnitude linear, pior em {at_ghz} GHz, o que uma estrutura passiva não pode "
        "fazer.",
    },
    "obs.reciprocity.evidence": {
        "en": "max|Smn - Snm| = {worst} ({worst_db} dB).",
        "pt": "max|Smn - Snm| = {worst} ({worst_db} dB).",
    },
    "obs.reciprocity.basis": {
        "en": "Reciprocity holds for any structure of ordinary passive materials, so "
        "a gap is a property of the measurement: calibration, connector "
        "repeatability, or drift between the two sweeps.",
        "pt": "A reciprocidade vale para qualquer estrutura de materiais passivos "
        "comuns, então uma diferença é uma propriedade da medição: calibração, "
        "repetibilidade do conector ou deriva entre as duas varreduras.",
    },
    # --------------------------------------- normalizing and framing the loss
    "obs.per_delay.finding": {
        "en": "That is {per_ns} dB per nanosecond of delay at {stop_ghz} GHz, which "
        "can be held against any other interconnect regardless of how long it is.",
        "pt": "Isso dá {per_ns} dB por nanossegundo de atraso em {stop_ghz} GHz, valor "
        "que pode ser confrontado com o de qualquer outra interconexão, "
        "independentemente do comprimento.",
    },
    "obs.per_delay.evidence": {
        "en": "{loss} dB over {delay} ns of propagation delay.",
        "pt": "{loss} dB ao longo de {delay} ns de atraso de propagação.",
    },
    "obs.per_delay.basis": {
        "en": "Normalizing by delay removes the length without requiring it to be known.",
        "pt": "Normalizar pelo atraso elimina o comprimento sem exigir que ele seja conhecido.",
    },
    "obs.rates.finding": {
        "en": "At the Nyquist frequency of common NRZ rates the channel costs {parts}.",
        "pt": "Na frequência de Nyquist das taxas NRZ usuais o canal consome {parts}.",
    },
    "obs.rates.evidence": {
        "en": "Insertion loss read at half each bit rate, within the {stop_ghz} GHz "
        "the file covers.",
        "pt": "Insertion loss lido na metade de cada taxa de bits, dentro dos "
        "{stop_ghz} GHz que o arquivo cobre.",
    },
    "obs.rates.basis": {
        "en": "NRZ signalling puts its fundamental at half the bit rate, so that is "
        "where a link budget is spent. Raw channel figures, with no equalization "
        "assumed.",
        "pt": "A sinalização NRZ coloca sua fundamental na metade da taxa de bits, e "
        "é ali que o link budget é gasto. Valores brutos do canal, sem supor "
        "nenhuma equalização.",
    },
    "obs.deviation.clean": {
        "en": "so the loss is almost entirely smooth attenuation and the structure is clean",
        "pt": "então a perda é quase toda atenuação suave e a estrutura é limpa",
    },
    "obs.deviation.structured": {
        "en": "so a noticeable part of the loss is structure rather than attenuation",
        "pt": "então uma parcela perceptível da perda é estrutural, não atenuação",
    },
    "obs.deviation.finding": {
        "en": "Insertion loss departs from its fitted trend by {rms} dB rms, peaking "
        "at {peak} dB near {at_ghz} GHz, {judgement}.",
        "pt": "O insertion loss se afasta da tendência ajustada em {rms} dB rms, com "
        "pico de {peak} dB perto de {at_ghz} GHz, {judgement}.",
    },
    "obs.deviation.evidence": {
        "en": "Fitted attenuation {formula} with f in GHz, explaining {quality}% of the variation.",
        "pt": "Atenuação ajustada {formula} com f em GHz, explicando {quality}% da variação.",
    },
    "obs.deviation.basis": {
        "en": "Insertion loss deviation against the four-term fitted attenuation of "
        "IEEE Std 802.3, which separates resonances and reflections from the smooth "
        "loss trend.",
        "pt": "Desvio do insertion loss em relação à atenuação ajustada de quatro "
        "termos da IEEE Std 802.3, que separa ressonâncias e reflexões da tendência "
        "suave de perda.",
    },
}


def translate(key: str, language: Language = DEFAULT_LANGUAGE, **values: object) -> str:
    """Return the interface text for a key, falling back to English.

    Parameters
    ----------
    key
        Dotted key, grouped by where the text appears.
    language
        Which language to render in.
    **values
        Substituted into the template with :meth:`str.format`. Numbers should
        already be formatted to the precision they are to be shown at, since
        this module does not know the physics they came from.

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

    text = entry.get(language) or entry[DEFAULT_LANGUAGE]
    # Formatting only when there is something to substitute leaves a template
    # containing a stray brace alone rather than raising on it.
    return text.format(**values) if values else text
