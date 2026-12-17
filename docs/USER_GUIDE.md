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

## Testar o reconhecimento de fala

```powershell
uv run jarvis-stt-test
```

Fale uma frase em português. O Jarvis mostra o texto reconhecido, onde rodou (GPU ou CPU) e quanto
tempo levou. Um "fator de tempo real" abaixo de 1 significa que ele transcreve mais rápido do que
você fala. Na primeira vez, o modelo é baixado (cerca de 1,6 GB para o `large-v3-turbo`).

Para comparar modelos com a mesma frase:

```powershell
uv run jarvis-stt-test --models small,medium,large-v3-turbo --save frase.wav
```

Para repetir exatamente o mesmo áudio em outro computador:

```powershell
uv run jarvis-stt-test --file frase.wav --models small,medium,large-v3-turbo
```

A gravação só é salva quando você usa `--save`.

## Conversar por texto

Com o Ollama aberto e pelo menos um modelo baixado (por exemplo, `ollama pull qwen3:4b`):

```powershell
uv run jarvis-chat
```

Digite a pergunta e tecle Enter. A resposta aparece enquanto é gerada; embaixo, o tempo até a
primeira palavra e a velocidade (tokens por segundo). Comandos: `/limpar` esquece a conversa e
`/sair` fecha (Ctrl+C também).

Para uma pergunta só:

```powershell
uv run jarvis-chat --once "Jarvis, quem é você?"
```

Sem configuração, o Jarvis usa o primeiro modelo instalado. Para fixar um, use `--model qwen3:4b`
ou defina `JARVIS_LLM_MODEL=qwen3:4b` no `.env`. A conversa fica só na memória e some ao fechar.

## Iniciar o Jarvis

```powershell
uv run jarvis
```

O Jarvis só aceita conexões do próprio computador (`127.0.0.1`). Essa trava é intencional.

## Privacidade

- Nada é enviado para a internet.
- Gravações de voz não são salvas por padrão (a partir do M1).
- O conteúdo das conversas não aparece nos logs.
