# Política de Segurança

## Reportando uma vulnerabilidade

Não abra uma issue pública para vulnerabilidades. Use o recurso
**Security → Report a vulnerability** (reporte privado) do repositório no GitHub. Inclua os passos
para reproduzir, o impacto e a versão (commit) afetada.

Nunca inclua senhas, tokens, chaves de API, gravações de voz ou documentos pessoais no relato.

## Versões suportadas

O projeto está em desenvolvimento inicial. Só o branch `main` recebe correções.

## Postura padrão

- O servidor escuta apenas em `127.0.0.1`. Expor na rede exige
  `JARVIS_ALLOW_NETWORK_EXPOSURE=true` e não é recomendado antes do M2 (autenticação).
- Credenciais vivem em variáveis de ambiente ou `.env` (ignorado pelo Git); nunca no código.
- Áudio bruto não é guardado por padrão; o conteúdo das conversas não vai para os logs.
- Documentos, páginas web e respostas da IA são tratados como entrada **não confiável**: nunca
  autorizam a execução de ferramentas.

O modelo de ameaças completo está em [docs/SECURITY_MODEL.md](docs/SECURITY_MODEL.md).
