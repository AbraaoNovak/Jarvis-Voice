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

Com o Ollama aberto e pelo menos um modelo baixado:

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

O modelo padrão é o `qwen3:4b-instruct-2507-q4_K_M` (veja abaixo). Para usar outro, passe `--model <modelo>` ou
defina `JARVIS_LLM_MODEL=<modelo>` no `.env`; com `JARVIS_LLM_MODEL=` vazio, o Jarvis usa o
primeiro modelo instalado em ordem alfabética. A conversa fica só na memória e some ao fechar.

Embaixo de cada resposta aparecem os tempos: primeira palavra, leitura do pedido (quanto o modelo
levou para ler as instruções e a conversa) e, se houve, a carga do modelo na memória.

### Qual modelo usar

Para conversar por voz, use um modelo **sem raciocínio obrigatório**. Modelos que "pensam" antes de
responder escrevem centenas de palavras de raciocínio a cada pergunta. No notebook de
desenvolvimento, isso levou 108 s até a primeira palavra.

| Modelo | Situação |
|---|---|
| `qwen3:4b` | Na versão atual do Ollama, aponta para a variante que sempre raciocina. **Evite para voz.** |
| `qwen3:4b-instruct-2507-q4_K_M` | **Padrão.** Variante sem raciocínio do Qwen3 4B (Apache-2.0). No notebook (6 GB): primeira palavra entre 0,4 e 1,6 s, cerca de 26 a 37 tokens/s, memória da conversa e data e hora corretas. |
| `gemma3:4b` | Alternativa sem raciocínio (termos de uso do Gemma). |

Se o modelo raciocinar, o `jarvis-chat` mostra `(pensando…)` e um aviso. O raciocínio nunca entra
na conversa nem será falado. Na primeira resposta de um modelo assim, o raciocínio aparece na tela
antes de ser reconhecido; o Jarvis então mostra a resposta limpa logo abaixo e, a partir da
segunda, já separa sozinho.

## Testar a voz

```powershell
uv run jarvis-tts-test
```

Na primeira vez, a voz é baixada (cerca de 60 MB, para `data/models/piper`). O Jarvis mostra a
voz em uso, a licença declarada por ela, quanto tempo levou para sintetizar e toca a fala.

Para comparar as vozes em português e escolher a que soa melhor para você:

```powershell
uv run jarvis-tts-test --voice pt_BR-cadu-medium
```

```powershell
uv run jarvis-tts-test --voice pt_BR-faber-medium
```

```powershell
uv run jarvis-tts-test --voice pt_BR-jeff-medium
```

Outras opções: `--text "sua frase"`, `--speed 1.2` (20% mais rápido), `--output "nome da saída"`
e `--save fala.wav` (o áudio só é salvo com essa opção). Para fixar a voz escolhida, defina
`JARVIS_TTS_VOICE` no `.env`.

## Conversar por voz (resposta falada)

```powershell
uv run jarvis-chat --speak
```

É o mesmo `jarvis-chat`, mas cada frase da resposta é falada assim que fica pronta, enquanto o
resto ainda está sendo gerado. Embaixo da resposta aparece `[voz: primeira fala em X s ...]`.
Ctrl+C interrompe a fala e encerra.

O raciocínio de modelos que "pensam" não é falado. A exceção é a primeira resposta de um modelo que
sempre raciocina, quando o raciocínio chega antes de poder ser reconhecido (veja "Qual modelo
usar"). Com o modelo padrão, isso não acontece.

## Conversar com o Jarvis por voz (ciclo completo)

```powershell
uv run jarvis-talk
```

Na primeira vez, o modelo de fala e a voz são baixados, o que pode levar alguns minutos. Depois,
a carga leva segundos e mostra o microfone, a saída, o modelo de fala, a voz e o modelo de IA em
uso.

- **Enter** começa a ouvir (aparece um medidor com o nível real do microfone). Fale e aperte
  **Enter** de novo para parar. O Jarvis mostra o que entendeu (`Você disse: ...`), escreve e fala
  a resposta.
- **Enter enquanto o Jarvis fala** interrompe a resposta e começa a ouvir de novo.
- Escrever uma pergunta e apertar Enter também funciona.
- `/cancelar` interrompe, `/limpar` esquece a conversa e `/sair` encerra.
- A gravação para sozinha depois de 30 s (`JARVIS_MAX_RECORD_SECONDS`).

Se algo não estiver disponível, o Jarvis avisa e segue com o resto: sem microfone, responde o que
for escrito; sem voz, só escreve; com o Ollama fechado, tenta de novo na próxima pergunta. Para
escolher o microfone, use o nome exato mostrado por `uv run jarvis-mic-test --list` em
`JARVIS_AUDIO_INPUT_DEVICE`.

## Iniciar o Jarvis com a interface

Compile a interface uma vez (veja "Compilar a interface" em docs/INSTALLATION.md) e inicie:

```powershell
uv run jarvis
```

Abra **http://127.0.0.1:8765** no navegador. Enquanto o microfone, a fala, a voz e o modelo
carregam, o selo no canto superior direito mostra "Carregando"; depois, "Pronto".

- **Falar:** clique no botão redondo (ou aperte **Espaço**) para começar a ouvir e de novo para
  parar. Ou **segure** o botão (ou o Espaço) enquanto fala e solte no fim.
- **Interromper:** apertar o botão enquanto o Jarvis responde corta a resposta e começa a ouvir.
  **Cancelar** só interrompe.
- **Escrever:** a caixa "Escreva uma pergunta…" funciona mesmo sem microfone.
- **Esquecer conversa** apaga o contexto da conversa atual (nada é salvo em disco).
- **Voz:** no painel "Voz", escolha outra voz na lista (as que dizem "baixar ~63 MB" são
  baixadas na hora, só na primeira vez). Enquanto ela carrega, a voz atual continua respondendo;
  a nova vale a partir da próxima resposta. Há sotaque do Brasil e de Portugal (Tugão).
  **Velocidade** (1,00× é a natural) e **Pausa entre frases** valem na próxima resposta. **Ouvir
  exemplo** fala uma frase de teste. As escolhas ficam salvas em `data\preferences.json` e voltam
  quando o Jarvis reinicia; apague esse arquivo para voltar ao que está no `.env`.
- **Painel à direita:** o nível real do microfone enquanto o Jarvis ouve, os modelos e
  dispositivos em uso, a memória da GPU e a atividade recente, com os tempos de cada resposta.

O navegador não usa o seu microfone: quem grava é o Jarvis, no próprio computador. A página não
carrega nada da internet.

O servidor carrega tudo em segundo plano e atende a interface pelo WebSocket `/api/ws`.
O Jarvis só aceita conexões do próprio computador (`127.0.0.1`), recusa pedidos endereçados a
outros nomes e só conversa com a própria interface. Essas travas são intencionais.

## Privacidade

- Nada é enviado para a internet.
- Gravações de voz não são salvas por padrão (a partir do M1).
- O conteúdo das conversas não aparece nos logs.
