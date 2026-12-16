# Guia do Usuário

> **M1 em andamento:** o Jarvis ainda não conversa. Por enquanto você pode verificar o computador,
> testar microfone e alto-falante e iniciar o backend. Este guia cresce a cada marco.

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

## Testar microfone e alto-falante

```powershell
uv run jarvis-mic-test
```

Fale durante 4 segundos enquanto a barra mostra o nível do microfone. Depois o Jarvis avalia o som
e toca a gravação de volta. Opções:

```powershell
uv run jarvis-mic-test --list
```

```powershell
uv run jarvis-mic-test --input "Nome exato do microfone" --output "Nome exato da saída"
```

| Resultado | O que fazer |
|---|---|
| "Nenhum som captado" | Verifique se o microfone está mudo, e em Configurações > Privacidade e segurança > Microfone ative "Permitir que aplicativos da área de trabalho acessem o microfone" |
| "Som muito baixo" | Aproxime-se ou aumente o volume em Configurações > Sistema > Som |
| "Som saturado" | Diminua o volume de entrada |

A gravação fica só na memória e não é salva. Dispositivos conectados com o Jarvis aberto só
aparecem depois de reiniciá-lo.

## Iniciar o Jarvis

```powershell
uv run jarvis
```

O Jarvis só aceita conexões do próprio computador (`127.0.0.1`). Essa trava é intencional.

## Privacidade

- Nada é enviado para a internet.
- Gravações de voz não são salvas por padrão (a partir do M1).
- O conteúdo das conversas não aparece nos logs.
