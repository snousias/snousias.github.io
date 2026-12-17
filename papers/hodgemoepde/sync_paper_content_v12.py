"""Typeset the v12 manuscript's abstract and results as HTML without paraphrasing or copy editing.

Successor of sync_paper_content.py (which converts the v8 manuscript and is kept unchanged).
Source: hodge_moe_pde_v12_NEURIPS_cleanup. The page shows
  - the architecture overview (figures/overview_landscape.pdf, caption from sections/03_overview.tex),
  - the abstract (sections/00_abstract.tex, text between \\begin{abstract} and \\end{abstract}),
  - Experiments: Simulation Setup and Results (sections/04_experiments.tex), with the floats the
    Results text refers to placed after the paragraph that first cites them:
      fig:qual, fig:experts and tab:main (defined at the top of sections/04_experiments.tex).
The ablation table (tab:appendix-main) is not shown; citations and references to content that is not on the
page link to the arXiv PDF. Citation numbers follow arxiv/arxiv.bbl of the source, so they match the arXiv
version built from it.

    python3 sync_paper_content_v12.py         # needs pandoc, pdftoppm, beautifulsoup4, pillow
"""
from pathlib import Path
from bs4 import BeautifulSoup
from PIL import Image
import re
import shutil
import subprocess
import hashlib
import json

ROOT = Path(__file__).resolve().parent
SOURCE = Path.home() / 'Dropbox/Workspace/01_3DMLCV_part_B/hodgeformer/experiments/regression_pdes_tetrahedral/paper/hodge_moe_pde_v12_NEURIPS_cleanup'
PAPER = 'https://arxiv.org/pdf/2610.20585'   # citations and off-page references link to the arXiv PDF
DPI = {'qual_compare_45_nounits_rdbu_orighf_rdbu_nohf_standalone.pdf': 250,
       'expert_areas_164_horizontal_standalone.pdf': 300}
WEB_NAME = {'overview_landscape.pdf': 'overview_landscape',
            'qual_compare_45_nounits_rdbu_orighf_rdbu_nohf_standalone.pdf': 'qual_compare_45_conductances',
            'expert_areas_164_horizontal_standalone.pdf': 'expert_areas_164'}
# Anchor text for references to content that is only in the paper PDF.
OFF_PAGE = {'tab:appendix-main': 'the ablation table of the paper',
            'sec:controller': 'Hodge controller'}

page = BeautifulSoup((ROOT / 'index.html').read_text(encoding='utf-8'), 'html.parser')
source_hashes = {}


def read(name):
    p = SOURCE / name
    raw = p.read_bytes()
    source_hashes[name] = hashlib.sha256(raw).hexdigest()
    return raw.decode('utf-8')


def uncomment(text):
    # A line holding only a comment is removed with its newline, as in TeX (no paragraph break).
    text = re.sub(r'(?m)^[ \t]*%[^\n]*\n', '', text)
    return re.sub(r'(?<!\\)%[^\n]*', '', text)


def argument(text, start):
    assert text[start] == '{'
    depth = 1
    i = start + 1
    while depth:
        if text[i] == '{' and text[i-1] != '\\': depth += 1
        if text[i] == '}' and text[i-1] != '\\': depth -= 1
        i += 1
    return text[start+1:i-1], i


arxiv = read('arxiv/arxiv.tex')
macros = '\n'.join(line for line in arxiv.splitlines() if line.startswith('\\newcommand'))
bibliography = read('arxiv/arxiv.bbl')
bibitems = list(re.finditer(r'\\bibitem(?:\[[^\]]*\])?\{([^}]+)\}', bibliography))   # labels span lines
citation_numbers = {m[1]: n+1 for n, m in enumerate(bibitems)}
warnings = []


def pandoc(tex):
    result = subprocess.run(['pandoc', '--from=latex', '--to=html5', '--mathjax', '--wrap=none', '--shift-heading-level-by=1'],
                            input=macros+'\n'+tex, text=True, capture_output=True, encoding='utf-8', check=True)
    if result.stderr.strip(): warnings.append(result.stderr.strip())
    soup = BeautifulSoup(result.stdout, 'html.parser')
    for citation in soup.select('.citation'):
        keys = citation['data-cites'].split()
        citation.clear()
        for n, key in enumerate(keys):
            if n: citation.append(', ')
            link = soup.new_tag('a', href=PAPER)
            link.string = '['+str(citation_numbers[key])+']'
            citation.append(link)
    return str(soup)


def web_image(filename):
    """PNG for the page and the file the figure links to at full resolution."""
    src = SOURCE / filename
    name = Path(filename).name
    if name == 'overview_landscape.pdf':           # unchanged since v8; keep the existing raster and PDF
        return 'assets/images/overview_landscape.png', 'static/papers/overview_landscape.pdf'
    stem = WEB_NAME[name]
    png = ROOT / 'assets/images' / (stem + '.png')
    subprocess.run(['pdftoppm', '-png', '-r', str(DPI[name]), '-singlefile', str(src), str(png.with_suffix(''))], check=True)
    shutil.copyfile(src, ROOT / 'static/papers' / (stem + '.pdf'))
    source_hashes[filename] = hashlib.sha256(src.read_bytes()).hexdigest()
    return 'assets/images/' + stem + '.png', 'static/papers/' + stem + '.pdf'


def figure(block, eager=False):
    label = re.search(r'\\label\{([^}]+)\}', block)[1]
    filename = re.search(r'\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}', block)[1]
    caption_tex, _ = argument(block, block.index('\\caption{') + len('\\caption'))
    caption_soup = BeautifulSoup(pandoc(caption_tex), 'html.parser')
    if caption_soup.p:
        caption_soup.p.unwrap()
    src, href = web_image(filename)
    width, height = Image.open(ROOT / src).size
    fig = BeautifulSoup('<figure class="paper-figure"><a target="_blank" rel="noopener noreferrer"><img decoding="async" loading="lazy"/></a><figcaption></figcaption></figure>', 'html.parser')
    fig.figure['id'] = label
    fig.a['href'] = href
    fig.a['aria-label'] = 'Open figure at full resolution'
    fig.img.attrs.update(src=src, width=str(width), height=str(height), alt=caption_soup.get_text(' ', strip=True))
    if eager:
        del fig.img['loading']
        fig.img['fetchpriority'] = 'high'
    fig.figcaption.append(caption_soup)
    return str(fig)


def float_blocks(tex):
    """Map label -> LaTeX block for every figure/figure*/table/table* environment in tex."""
    out = {}
    for m in re.finditer(r'\\begin\{(figure|table)\*?\}(?:\[[^\]]*\])?[\s\S]*?\\end\{\1\*?\}', tex):
        out[re.search(r'\\label\{([^}]+)\}', m[0])[1]] = m[0]
    return out


placeholder_blocks = {}


def placeholder(html_block):
    key = 'PAPERFIGUREBLOCK' + str(len(placeholder_blocks))
    placeholder_blocks[key] = html_block
    return '\n\n' + key + '\n\n'


def table_tex(block):
    block = re.sub(r'\\begin\{table\*?\}(?:\[[^\]]*\])?', r'\\begin{table}', block).replace('\\end{table*}', '\\end{table}')
    return block.replace(r'\begin{comparisontable}', r'\begin{tabular}{lrccccccc}').replace(r'\end{comparisontable}', r'\end{tabular}')


converted_sections = []


def add_section(name, tex):
    html = pandoc(tex)
    for key, block in placeholder_blocks.items():
        html = html.replace('<p>'+key+'</p>', block)
    converted_sections.append((name, tex, html))


# --- sources -----------------------------------------------------------------------------------------------
abstract_src = uncomment(read('sections/00_abstract.tex'))
overview_src = uncomment(read('sections/03_overview.tex'))
experiments_src = uncomment(read('sections/04_experiments.tex'))
floats = {**float_blocks(overview_src), **float_blocks(experiments_src)}

abstract = abstract_src[abstract_src.index(r'\begin{abstract}') + len(r'\begin{abstract}'):abstract_src.index(r'\end{abstract}')]
abstract = r'\section{Abstract}\label{abstract}' + '\n' + abstract

arch = floats['fig:arch']
arch_caption, _ = argument(arch, arch.index('\\caption{') + len('\\caption'))
overview = figure(r'\begin{figure}\includegraphics{figures/overview_landscape.pdf}\caption{' + arch_caption + r'}\label{fig:arch}\end{figure}', eager=True)

# Experiments section without its floats; each float is placed after the paragraph that first refers to it.
body = experiments_src.replace(floats['tab:appendix-main'], '')
body = body[body.index(r'\section{Experiments}'):]
paragraphs = re.split(r'\n\s*\n', body)
shown = {'fig:qual': lambda: placeholder(figure(floats['fig:qual'])),
         'fig:experts': lambda: placeholder(figure(floats['fig:experts'])),
         'tab:main': lambda: table_tex(floats['tab:main'])}
placed = set()
out = []
for para in paragraphs:
    out.append(para)
    for label, make in shown.items():
        if label not in placed and re.search(r'\\[cC]ref\{[^}]*' + re.escape(label) + r'[,}]', para):
            out.append(make())
            placed.add(label)
assert placed == set(shown), placed
experiments = '\n\n'.join(out)

add_section('00_abstract.tex', abstract)
add_section('04_experiments.tex', experiments)

# --- page assembly (header, resource links and footer of the existing page are kept) --------------------------
main = page.main
main.clear()
teaser = BeautifulSoup('<section class="hero teaser"><div class="container is-max-desktop"><div class="hero-body"></div></div></section>', 'html.parser')
teaser.select_one('.hero-body').append(BeautifulSoup(overview, 'html.parser'))
main.append(teaser)
for (name, original, html) in converted_sections:
    section = page.new_tag('section', attrs={'class': 'section', 'data-source': 'sections/'+name})
    container = page.new_tag('div', attrs={'class': 'container is-max-desktop content paper-text'})
    container.append(BeautifulSoup(html, 'html.parser'))
    section.append(container)
    main.append(section)

# Resolve TeX cross-references as web links; reference labels are presentation only.
targets = {t['id']: t for t in page.select('[id]')}
source_titles = {}
for path in list((SOURCE/'sections').glob('*.tex')) + list((SOURCE/'supplementary').glob('*.tex')):
    text = uncomment(path.read_text(encoding='utf-8'))
    for match in re.finditer(r'\\(?:sub)*section\*?\{([^}]+)\}\s*\\label\{([^}]+)\}', text):
        source_titles[match[2]] = match[1]
unresolved = []
for anchor in page.select('a[data-reference]'):
    key = anchor['data-reference']
    target = targets.get(key)
    if target is not None:
        if target.name in ['h2', 'h3', 'h4']:
            anchor.string = target.get_text(' ', strip=True)
        elif key.startswith('tab:'):
            anchor.string = 'Table '+str([t['id'] for t in page.select('[id^="tab:"]')].index(key)+1)
        elif key.startswith('fig:'):
            anchor.string = 'Figure '+str([t['id'] for t in page.select('figure[id]')].index(key)+1)
        else:
            anchor.string = 'Equation'
    else:
        anchor['href'] = PAPER
        anchor['target'] = '_blank'
        anchor['rel'] = 'noopener noreferrer'
        if key in OFF_PAGE:
            text = OFF_PAGE[key]
            # \\Cref (sentence start) gives reference type 'ref+Label'
            anchor.string = text[0].upper() + text[1:] if anchor.get('data-reference-type', '').endswith('Label') else text
        elif key in source_titles:
            anchor.string = source_titles[key]
        else:
            unresolved.append(key)
            anchor.string = 'paper'
assert not unresolved, unresolved

for heading in main.select('h2'):
    heading['class'] = ['title', 'is-5', 'has-text-centered']
for heading in main.select('h3'):
    heading['class'] = ['title', 'is-6', 'section-heading']
for table in main.select('table'):
    wrapper = page.new_tag('div', attrs={'class': 'table-scroll', 'role': 'region', 'aria-label': 'Paper results table', 'tabindex': '0'})
    table.wrap(wrapper)
    for row in table.select('tbody tr'):
        if 'Hodge-routed MoE' in row.get_text(): row['class'] = ['ours']
for math in main.select('.math.display'):
    value = math.get_text()
    labels = re.findall(r'\\label\{([^}]+)\}', value)
    value = re.sub(r'\\label\{[^}]+\}', '', value).replace(r'\begin{equation}', '').replace(r'\end{equation}', '')
    math.string = value
    wrapper = page.new_tag('div', attrs={'class': 'equation'})
    math.wrap(wrapper)
    for label in labels:
        wrapper.insert_before(page.new_tag('span', id=label))


# --- verbatim check: prose and mathematics of every converted section are unchanged by the page assembly -------
def normalize(text):
    return ' '.join(text.split())


def prose_only(fragment):
    soup = BeautifulSoup(str(fragment), 'html.parser')
    for node in soup.select('.math, .citation, a[data-reference]'):
        node.decompose()
    return normalize(soup.get_text(' ', strip=True))


def math_only(fragment):
    soup = BeautifulSoup(str(fragment), 'html.parser')
    values = []
    for node in soup.select('.math'):
        value = re.sub(r'\\label\{[^}]+\}', '', node.get_text())
        values.append(normalize(value.replace(r'\begin{equation}', '').replace(r'\end{equation}', '')))
    return values


for name, original, html in converted_sections:
    actual = page.select_one('[data-source="sections/'+name+'"]')
    assert prose_only(html) == prose_only(actual), 'Prose changed: '+name
    assert math_only(html) == math_only(actual), 'Mathematics changed: '+name

(ROOT/'index.html').write_text(str(page).rstrip()+'\n', encoding='utf-8')
(ROOT/'paper-content-provenance.json').write_text(json.dumps({
    'source_directory': str(SOURCE),
    'paper_pdf': PAPER + ' (citation numbers from arxiv/arxiv.bbl of the source)',
    'conversion': 'Pandoc LaTeX to HTML; no paraphrasing or copy editing',
    'source_sha256': source_hashes}, indent=2)+'\n', encoding='utf-8')
print(json.dumps({'source_sections': len(converted_sections), 'figures': len(page.select('figure')),
                  'tables': len(page.select('table')), 'references': len(bibitems),
                  'prose_and_equation_preservation': 'PASS', 'pandoc_warnings': warnings}, ensure_ascii=True))
