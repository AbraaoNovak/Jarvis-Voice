# Relatório de Pesquisa: M0

Data: 2026-12-16. Commits auditados em [`references/manifest.toml`](../references/manifest.toml).

## 1. Onde e como a pesquisa foi feita

A pesquisa rodou num **container Linux na nuvem** (sessão do Claude Code), não no computador Windows
do projeto. Por isso:

| Item do protocolo | Situação |
|---|---|
| 1. Diretório local do projeto | ✅ Inspecionado: clone vazio, sem commits |
| 2. Git | ✅ 2.43 no container. **No Windows: verificar** com `jarvis-doctor` |
| 3. Python | ✅ 3.12.13 instalado via `uv` no container. **No Windows: verificar** |
| 4. GPU NVIDIA / CUDA | ❌ **Impossível daqui**: o container não tem GPU |
| 5. Dispositivos de áudio | ❌ **Impossível daqui**: o container não tem som |
| 6. Ollama e modelos | ❌ **Impossível daqui**: o Ollama roda no Windows |
| 7. Repositório GitHub alvo | ✅ `AbraaoNovak/Jarvis-Voice`: público, vazio (size 0), sem licença, branch padrão `main` |
| 8. Repositórios de referência | ✅ 7 clonados em commits fixos |
| 9. Documentação e código | ✅ Lidos (seções 3 a 6) |
| 10. Licenças | ✅ Seção 7 e [THIRD_PARTY_COMPONENTS](THIRD_PARTY_COMPONENTS.md) |
| 11. Dependências e limitações | ✅ Seção 8 |

Para fechar os itens 2 a 6, o M0 entrega o comando **`jarvis-doctor`**, que verifica no seu Windows:
Python, Git, GPU (nome, VRAM, driver, *compute capability*), CUDA para o STT, microfones e
alto-falantes, e o Ollama com os modelos instalados. **A saída dele é a primeira entrada do M1.**

Correções ao prompt mestre encontradas na pesquisa:

- O openWakeWord fica em `github.com/dscripka/openWakeWord`. O endereço `openWakeWord/openWakeWord`
  não existe.
- `rhasspy/piper` foi **arquivado**, e o desenvolvimento passou para `OHF-Voice/piper1-gpl`, com a
  **licença trocada de MIT para GPL-3.0**.
- O diretório `echod/` não existe no `techo5-dot`. O daemon fica em `techo5/echod` e é compilado
  por dispositivo com *build tags*.

## 2. Hardware: duas máquinas

O desenvolvimento acontece em duas máquinas Windows 11, e o uso definitivo será no desktop:

| | Notebook (desenvolvimento) | Desktop (uso definitivo) |
|---|---|---|
| Verificação | ✅ `jarvis-doctor` em 2026-12-16 | ❌ Declarado, ainda não verificado |
| GPU | RTX 3060 Laptop, **6 GB**, driver 621.40 | **RTX 5060 Ti, 16 GB** |
| Arquitetura | Ampere, *compute capability* 8.6 | Blackwell, *compute capability* 12.0 |
| Python / Git | 3.12 / 2.56.1 | ? |
| Ollama | Não instalado | ? |
| CPU / RAM | ? | Ryzen 5 5600 / 32 GB |

Consequências:

- **VRAM:** no notebook, STT e LLM dividem 6 GB, o que pede modelos menores (Whisper `small`,
  `medium` ou `turbo` em int8 e um LLM de 3 a 4B). Os modelos são configurados por máquina no
  `.env`, que não é versionado.
- **Paridade:** "funciona no notebook" não prova que funciona no desktop. Todo marco é aceito
  depois de rodar `jarvis-doctor` e o teste de voz **também no desktop**. Os modelos padrão finais
  vêm de medições feitas no desktop.
- **Áudio:** os dispositivos diferem entre as máquinas. A escolha é salva por nome, com fallback
  para o dispositivo padrão do sistema.

### Risco do desktop (Blackwell)

A RTX 5060 Ti é da geração **Blackwell** (*compute capability* 12.0, `sm_120`). Isso traz o risco
técnico mais relevante do M1: GPUs Blackwell pedem **CUDA 12.8 ou mais recente**, e cada biblioteca
precisa ter sido compilada com suporte a `sm_120`. Isso afeta o CTranslate2 (base do
faster-whisper), o ONNX Runtime GPU e o PyTorch, se o Kokoro for adotado. O Ollama distribui seus
próprios binários CUDA, e esse costuma ser o caminho mais fácil. **Nada disso pode ser presumido**:
o `jarvis-doctor` testa a CUDA do CTranslate2, e o M1 mede uma transcrição real. Se falhar, o STT
roda na CPU (`int8`), que é lento mas funciona.

## 3. TECHO5 Dot: o que é

O [TECHO5 Dot](https://github.com/HuskerMinion/techo5-dot) (MIT) **substitui o Fire OS** de vários
Echo Dot por um Linux Alpine mínimo com um único daemon em Go (`echod`). O aparelho vira um
**satélite de voz do Home Assistant**:

- **Wake word no próprio aparelho** (microWakeWord, TFLite), incluindo os modelos "Jarvis" e
  "Hey Jarvis" da coleção da comunidade.
- **Microfones:** média dos 7 microfones com cancelamento de eco (NLMS de 1024 *taps*). Os autores
  mediram que o *beamforming* delay-and-sum **não trouxe ganho** no anel de 72 mm do Dot 2.
- **Protocolo:** a API nativa do ESPHome (criptografada) até o Home Assistant. O Home Assistant faz
  STT, IA e TTS no pipeline que o usuário configurar.
- **Atualizações assinadas** (ed25519) com slots A/B e rollback automático.
- **Segurança:** firewall de entrada restritivo e SSH desligado por padrão, aceitando só chave.

### Echo Dot 4ª geração (`brownie`, B7W64E): o alvo da fase 4

| Aspecto | Situação no TECHO5 |
|---|---|
| SoC | MediaTek MT8512, SPI NAND com UBI, 2 slots de boot, userspace 32-bit |
| Funciona | Wake word e Assist, alto-falante (TAS5805M), **4 microfones** (TLV320ADC5140), anel de LED, botões, sensor de luz, Wi-Fi (MT7663) |
| Não funciona | Bluetooth, saída de 3,5 mm |
| Testado em | **Apenas 2 unidades** |
| Instalação | **Exige abrir o aparelho e soldar fios USB** nos pads TM48 (D+), TM49 (D−) e TM92 (GND). **O pad TM91 (12 V) fica ao lado e queimou a primeira placa.** O instalador roda em **Linux** (há relato com macOS). Windows não é suportado |
| Reversão | `--select-a` volta ao Fire OS, que fica intacto no slot A, se não for usado `--techo5-only` |

Conclusão: a fase 4 tem **risco real de dano permanente ao hardware**. Fica fora do escopo até o
M7 e exige sua aprovação explícita. Nenhuma operação no Echo Dot foi feita.

### O achado mais importante para o Jarvis

O TECHO5 tem o modo **"Voice without Home Assistant"** (`techo5/docs/setup.md`). Nele, o aparelho
dispensa o Home Assistant e usa:

1. um servidor **Wyoming** de STT (por exemplo, faster-whisper), em `host:porta`;
2. um servidor **Wyoming** de TTS (por exemplo, Piper), em `host:porta`;
3. um **endpoint de chat no estilo OpenAI** (`/v1/chat/completions`), como Ollama ou llama.cpp.

**Consequência arquitetural:** se o Jarvis expuser esses três protocolos padrão, um Echo Dot com
TECHO5 vira um satélite do Jarvis **sem escrever firmware nenhum**. Ainda haverá trabalho próprio:
o modelo de chat do TECHO5 chama ferramentas do aparelho (timers, alarmes, volume), então o endpoint
do Jarvis precisa repassar *tool calls* do jeito que o TECHO5 espera. Isso será estudado no M7.

### O que o TECHO5 não faz

- Não é um assistente: não tem LLM, memória nem base de conhecimento. É um satélite de áudio.
- Não roda no Windows (o instalador do Dot 4 é só para Linux).
- Fora do modo direto, depende do Home Assistant para tudo o que é inteligente.

### O que o Jarvis pode reaproveitar (como conceito, não como código)

| Conceito do TECHO5 | Uso no Jarvis |
|---|---|
| Satélite fino + servidor inteligente | Arquitetura de "fontes de áudio" plugáveis (seção 3 da [ARCHITECTURE](ARCHITECTURE.md)) |
| Wyoming + chat estilo OpenAI | Protocolos de integração da fase 4 (M7) |
| "Depois que um pedido leu web, calendário ou lista, nada nele pode alterar estado" | Regra de *taint* do registro de ferramentas (M5, [SECURITY_MODEL](SECURITY_MODEL.md)) |
| Ducking e "quase-acerto" do wake word | Ideias de UX para o M4 |
| Atualizações assinadas, firewall e SSH desligado por padrão | Postura de segurança para a fase de nuvem |
| Gravar exemplos de wake word desligado por padrão | Política de retenção de áudio |

Nenhum código do TECHO5 foi copiado. Ele é em Go e firmware; o Jarvis é Python no desktop.

## 4. Voz

### STT: faster-whisper 1.2.1 (MIT)

- Usa CTranslate2 4.x, que **só suporta CUDA 12 com cuDNN 9**. No Windows, as DLLs de cuBLAS e cuDNN
  precisam estar no `PATH` (pacotes pip `nvidia-*-cu12` ou o pacote do Purfview).
- **Já traz o Silero VAD v6 em ONNX** (`faster_whisper/assets/silero_vad_v6.onnx`), então temos
  VAD sem instalar o PyTorch.
- Candidatos a medir no M1, com 16 GB de VRAM e fala em português: `large-v3-turbo` (float16),
  `large-v3` (int8_float16) e, para CPU, `small` ou `medium` (int8). A escolha será por **medição**
  (latência e acerto num conjunto fixo de frases), não por suposição.

### TTS

| | Piper (`piper-tts` 1.9.2) | Kokoro (`kokoro` 0.9.4) |
|---|---|---|
| Licença do código | **GPL-3.0** (repo novo) | Apache-2.0 |
| Vozes pt-BR | `faber`, `cadu`, `jeff` (medium) e `edresson` (low) | `lang_code='p'` (pt-BR). Vozes no Hugging Face, não verificadas daqui |
| Motor | ONNX Runtime, leve, tempo real na CPU | **PyTorch + transformers** (pesado; Blackwell pede build cu128) |
| Python | ≥3.9 | **<3.13** (motivo de fixarmos o 3.12) |
| Fonemas | espeak-ng embutido | misaki, com espeak-ng como fallback para pt |

A licença de cada voz Piper vem no `MODEL_CARD` dela e precisa ser lida antes de baixar. Decisão em
[TECHNOLOGY_DECISIONS](TECHNOLOGY_DECISIONS.md#td-05--tts-proposta): Piper é o padrão do M1, atrás de uma
interface de provedor, e o Kokoro entra como segundo provedor para um teste de audição comparativo.

### Wake word: openWakeWord 0.6.0

- O código é **Apache-2.0**, mas os **modelos pré-treinados são CC BY-NC-SA 4.0** (uso não
  comercial). Isso serve para uso pessoal. Para uso comercial, seria preciso treinar um modelo
  próprio.
- Tem o modelo pronto **"hey jarvis"**. Para "Jarvis" sozinho, é preciso treinar (há notebook com
  dados sintéticos).
- No Windows, roda só com ONNX Runtime (o tflite não é suportado lá).

## 5. IA: Ollama

Expõe a API nativa (`/api/chat`, `/api/tags`, com streaming) e uma API compatível com OpenAI
(`/v1`). Os modelos serão **descobertos em tempo de execução** (`/api/tags`), nunca fixados no
código. Com 16 GB de VRAM divididos com o STT (cerca de 2 a 3 GB para o `large-v3-turbo`), cabem
modelos de 7B a 14B quantizados em Q4. A recomendação concreta virá do inventário feito pelo
`jarvis-doctor`.

## 6. Repositório alvo

Público, vazio e sem licença. Nada a preservar. O trabalho deste ambiente vai para o branch
`claude/bold-newton-sf6jkx`. O merge em `main` cabe a você, depois de revisar.

## 7. Licenças: resumo

| Componente | Licença | Implicação |
|---|---|---|
| TECHO5 / TECHO5 Dot | MIT | Só referência. Se algo for reaproveitado, manter o aviso |
| faster-whisper, CTranslate2 | MIT | Sem restrição relevante |
| Silero VAD (dentro do faster-whisper) | MIT | Sem restrição relevante |
| openWakeWord: código | Apache-2.0 | Manter o NOTICE |
| openWakeWord: modelos | **CC BY-NC-SA 4.0** | Só uso não comercial |
| Piper (piper1-gpl) | **GPL-3.0** | Se o Jarvis for distribuído junto com ele, o conjunto segue a GPL. MIT e Apache-2.0 são compatíveis |
| Vozes Piper | Variam por voz | Ler o MODEL_CARD |
| Kokoro | Apache-2.0 | Sem restrição relevante |
| Ollama | MIT | Serviço externo |
| Modelos LLM | Variam (Llama, Qwen, Gemma…) | Registrar ao adotar |

Nenhum firmware da Amazon, chave ou binário proprietário foi baixado ou incluído.

## 8. Limitações e riscos técnicos

| Risco | Impacto | Mitigação |
|---|---|---|
| CUDA em Blackwell (`sm_120`) nas libs Python | STT na CPU (lento) | `jarvis-doctor`, teste real no M1, fallback para CPU int8 |
| VRAM disputada por STT, LLM e TTS | Erro de memória ou lentidão | Medir o uso, escolher tamanhos, TTS na CPU |
| WASAPI exige a taxa de amostragem nativa do dispositivo | Erro ao abrir o microfone | Capturar na taxa nativa e reamostrar para 16 kHz |
| Qualidade do pt-BR no TTS | Voz pouco natural | Duas engines atrás de uma interface e teste de audição |
| Licença NC dos modelos de wake word | Bloqueia uso comercial | Registrado. Modelo próprio, se necessário |
| Echo Dot 4: solda, 12 V e 2 unidades testadas | Placa queimada | Só no M7, com aprovação explícita |
| Prompt injection via documentos (M3) | Ações indevidas | Separar dados de instruções e *taint* de ferramentas |
