# Guia do Usuário

> **M0:** o Jarvis ainda não conversa. Por enquanto você pode verificar se o computador está pronto
> para o M1 e iniciar o backend. Este guia cresce a cada marco.

## Verificar se o computador está pronto

```powershell
uv run jarvis-doctor
```

| Marca | Significado |
|---|---|
| `[ OK ]` | Pronto |
| `[AVISO]` | Funciona, mas com limitação (por exemplo, sem GPU o STT roda na CPU) |
| `[ERRO]` | Impede o funcionamento; veja a [solução de problemas](INSTALLATION.md#6-solução-de-problemas) |
| `[ -- ]` | Componente de um marco futuro, ainda não instalado |

## Iniciar o Jarvis

```powershell
uv run jarvis
```

O Jarvis só aceita conexões do próprio computador (`127.0.0.1`). Essa trava é intencional.

## Privacidade

- Nada é enviado para a internet.
- Gravações de voz não são salvas por padrão (a partir do M1).
- O conteúdo das conversas não aparece nos logs.
