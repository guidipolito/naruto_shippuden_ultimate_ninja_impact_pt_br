# Naruto Shippuden: Ultimate Ninja Impact (PSP) — Tradução PT-BR

Projeto de tradução para **Português do Brasil (PT-BR)** da versão europeia **`ULES-01537`** (*Naruto Shippuden: Ultimate Ninja Impact (Europe) (En,Fr,De,Es,It)*).

> **Aviso legal:** Este repositório **não contém** nenhuma ISO, arquivo de jogo ou ativo protegido por direitos autorais. Ele contém apenas ferramentas, arquivos de texto traduzidos e o patch binário `.xdelta`.

## Créditos
- **Tradução PT-BR:** Dipolito

## Screenshots
| | |
|---|---|
| ![Ultimate Road](screenshots/01_ultimate_road.jpg) | ![Cutscene](screenshots/02_cutscene.jpg) |
| ![Tutorial Mapa-Múndi](screenshots/03_tutorial_mapa.jpg) | ![Resumo da Missão](screenshots/04_missao_resumo.jpg) |
| ![Gameplay HUD](screenshots/05_gameplay_hud.jpg) | |

## Como aplicar o patch (`.xdelta`)
Você precisa da sua própria cópia limpa da ISO europeia:
- **Title ID:** `ULES-01537`
- **SHA-256 original:** `294a3c718e21a4587218d90fb50590477676100b717f6ffbfef0013144a8ed9e`

Usando `xdelta` (versão 1.1.3):
```bash
xdelta patch patch/Naruto_Impact_ULES-01537_PT-BR.xdelta "Naruto Shippuden - Ultimate Ninja Impact (Europe) (En,Fr,De,Es,It).iso" "Naruto_Impact_PT-BR.iso"
```

- **SHA-256 esperado da ISO traduzida:** `4607ac3e9b7910f3fd5fd0347617a503a428f88a719abe69969840f72834dd79`

## Estrutura do Repositório
- `patch/Naruto_Impact_ULES-01537_PT-BR.xdelta` — patch binário (4,6 MB)
- `translation/` — textos em PT-BR (`strings.csv`, `cdl_en.json`, `utf8_bom_en.json`) e `glossary_pt_br.md`
- `tools/` — scripts e utilitários de extração, reimportação, compressão Racjin LZ, PGD (`pgd_tool.c`, `pgd_encrypt.c`), MD5 e patch de ISO9660

## Ferramentas externas necessárias para recompilar do zero
- [John-K/pspdecrypt](https://github.com/John-K/pspdecrypt) (fornece `libkirk`)
- [Raw-man/Racjin-de-compression](https://github.com/Raw-man/Racjin-de-compression) (fornece o codec LZ da Racjin)
- Python 3 (`Pillow`, `numpy`), `gcc`, `g++`, `ffmpeg`, `7z` / `isoinfo`
