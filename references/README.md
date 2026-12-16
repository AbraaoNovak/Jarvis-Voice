# references/

Repositórios de terceiros estudados como **referência técnica**. Não fazem parte do Jarvis, não são
versionados aqui e não devem ser importados pelo código em `app/`.

```powershell
uv run python scripts/fetch_references.py            # todos
uv run python scripts/fetch_references.py --only techo5-dot
```

Cada repositório é baixado no commit exato auditado, listado em [manifest.toml](manifest.toml).
Licenças e o que cada um ensina ao projeto: [docs/THIRD_PARTY_COMPONENTS.md](../docs/THIRD_PARTY_COMPONENTS.md)
e [docs/RESEARCH_REPORT.md](../docs/RESEARCH_REPORT.md).

Regras: não modifique estes clones nem envie alterações aos projetos originais. Se algum código for
reaproveitado no Jarvis, preserve o aviso de copyright, registre a origem e o commit, e documente as
alterações em `THIRD_PARTY_COMPONENTS.md`.
