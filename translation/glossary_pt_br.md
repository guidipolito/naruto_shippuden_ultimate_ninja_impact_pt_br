# Glossário e Diretrizes de Tradução — PT-BR
**Jogo:** *Naruto Shippuden: Ultimate Ninja Impact* (`ULES-01537`, Europe)

## 1. Terminologia Oficial (Anime/Mangá no Brasil)
| Inglês (EN) | Português (PT-BR) | Notas |
|---|---|---|
| Hidden Leaf Village / Leaf Ninja | Vila Oculta da Folha / Ninja da Folha | Manter "Konoha" quando usado no original |
| Hidden Sand Village | Vila Oculta da Areia | |
| Kazekage Rescue | Resgate do Kazekage | Capítulo 1 |
| Akatsuki | Akatsuki | Nome próprio |
| Chakra | Chakra | Não traduzir |
| Jutsu / Ninjutsu / Taijutsu / Genjutsu | Jutsu / Ninjutsu / Taijutsu / Genjutsu | Manter termos consagrados |
| Rasengan / Wind Style: Rasen Shuriken | Rasengan / Estilo Vento: Rasen Shuriken | |
| Chidori | Chidori | |
| Sage Mode | Modo Sábio | |
| 9-Tails | 9 Caudas / Kurama | Preferir "9 Caudas" por espaço de tela |
| Mission / Rank | Missão / Rank | |
| Story Mode | Modo História | |
| Confirm / Back / Skip | Confirmar / Voltar / Pular | |
| Yes / No | Sim / Não | |
| Main Menu | Menu Principal | |
| Install Data | Dados de Instalação | |
| Save Data / Options Data | Dados Salvos / Dados de Opções | |

## 2. Regras Técnicas (`0001.BIN`)
- **Tokens de controle:** nunca altere ou remova `<8001>` (quebra de linha), `<8037>` (espaço), `<8038>` (nova linha), `%s`, `×`, `○`, `△`, `□`.
- **Mensagens UTF-8 BOM (`471_3b7800.bin`, `488_469000.bin`):** respeitar estritamente `max_bytes` definido em `work/translation/utf8_bom_en.json`.
- **Blocos `CDL!`:** cada sub-bloco possui seu próprio atlas de glifos 4bpp (`Chunk 0`), tabela de largura (`Chunk 1`) e dicionário UTF-16LE (`Chunk 2`).
  - Se uma tradução introduzir um acento (`á à â ã é ê í ó ô õ ú ç`) ausente no dicionário local daquele sub-bloco, `rebuild_0001.py` avisa e aplica fallback sem acento para evitar glifos corrompidos.
  - Para acentuação 100% nativa em todos os 844 blocos, o próximo passo de engenharia é adicionar um gerador de atlas 4bpp (ex.: via FreeType/Pillow) para expandir `Chunk 0` e `Chunk 1` automaticamente.

## 3. Fluxo de Trabalho
1. Editar o campo `"pt_br"` em `work/translation/utf8_bom_en.json` e `work/translation/cdl_en.json`.
2. Executar `python3 work/tools/rebuild_0001.py`.
3. Verificar a saída `work/out/0001.BIN` e `work/out/0001.md5`.
4. Atualizar a ISO com `python3 work/tools/build_iso.py`.
