# Instalação (Windows 11)

> Os comandos abaixo foram validados no Linux (container de desenvolvimento) e no CI com Windows.
> Na sua máquina, a confirmação vem pelo `jarvis-doctor`.

## 1. Pré-requisitos

Abra o **PowerShell** (não precisa ser administrador).

**Git:**

```powershell
winget install --id Git.Git -e
```

**uv** (gerencia o Python e as dependências; instala o Python 3.12 sozinho):

```powershell
winget install --id astral-sh.uv -e
```

Feche e reabra o PowerShell, depois confira:

```powershell
git --version
uv --version
```

**Driver NVIDIA** atualizado (para a RTX 5060 Ti, um driver com suporte a CUDA 12.8 ou mais
recente). Confira:

```powershell
nvidia-smi
```

**Node.js LTS** (só para compilar a interface; o Jarvis não usa o Node para rodar):

```powershell
winget install --id OpenJS.NodeJS.LTS -e
```

Feche e reabra o PowerShell e confira que a versão é 22.22 ou mais nova:

```powershell
node --version
```

**Ollama** (necessário a partir do M1): instale pelo site oficial (https://ollama.com) e confira:

```powershell
ollama --version
ollama list
```

## 2. Instalar o Jarvis

```powershell
git clone https://github.com/AbraaoNovak/Jarvis-Voice.git
cd Jarvis-Voice
uv sync
```

Resultado esperado: o `uv` baixa o Python 3.12 (se preciso), cria `.venv\` e instala as versões
exatas do `uv.lock`. No Windows isso inclui as bibliotecas CUDA da NVIDIA (cuBLAS e cuDNN, cerca
de 1 GB), usadas pelo reconhecimento de fala na GPU. Num computador sem GPU NVIDIA, use
`uv sync --no-group cuda`.

### Compilar a interface

```powershell
cd frontend
npm ci
npm run build
cd ..
```

O `npm ci` instala as versões exatas do `package-lock.json` sem rodar scripts de instalação dos
pacotes (`.npmrc`). O resultado vai para `frontend\dist`, que o `uv run jarvis` serve em
http://127.0.0.1:8765. Repita o `npm run build` depois de cada `git pull` que mude a interface.

## 3. Diagnóstico

```powershell
uv run jarvis-doctor
```

Exemplo de saída esperada:

```
[ OK ]   python         Python 3.12.
[ OK ]   platform       Windows 11 (AMD64).
[ OK ]   git            git version 2.x
[ OK ]   nvidia_gpu     NVIDIA GeForce RTX 5060 Ti, 16311 MiB, driver ..., compute capability 12.0.
[ OK ]   stt_cuda       CUDA disponível para o STT (1 GPU). Teste com 'jarvis-stt-test'.
[ OK ]   audio_devices  2 entrada(s), 1 saída(s). Teste com 'jarvis-mic-test'.
[ OK ]   tts_voice      Voz pt_BR-cadu-medium instalada. Teste com 'jarvis-tts-test'.
[ OK ]   ollama         Ollama x.y.z, N modelo(s); em uso: qwen3:4b (automático). Teste com 'jarvis-chat'.
```

Para o relatório completo (útil para compartilhar):

```powershell
uv run jarvis-doctor --json > diagnostico.json
```

O relatório inclui nomes de dispositivos e o caminho do Python. Ele não contém senhas nem chaves.

## 4. Iniciar o backend

```powershell
uv run jarvis
```

Abra http://127.0.0.1:8765/api/health. O resultado esperado é `{"status":"ok","version":"0.1.0"}`.
Em modo de desenvolvimento, a documentação da API fica em http://127.0.0.1:8765/api/docs.
Pare com `Ctrl+C`.

## 5. Configuração (opcional)

```powershell
Copy-Item .env.example .env
notepad .env
```

## 6. Solução de problemas

| Sintoma | Causa provável | Solução |
|---|---|---|
| `uv` não reconhecido | PATH não atualizado | Feche e reabra o PowerShell |
| `Configuração inválida ... expose Jarvis to the network` | `JARVIS_HOST` diferente de `127.0.0.1` | Volte para `127.0.0.1` ou defina `JARVIS_ALLOW_NETWORK_EXPOSURE=true` conscientemente |
| Porta 8765 em uso | Outro programa na porta | `JARVIS_PORT=8766` no `.env` |
| `nvidia_gpu` com aviso | Driver ausente ou antigo | Atualize pelo NVIDIA App ou pelo site da NVIDIA |
| `ollama` com aviso | Ollama fechado | Abra o app Ollama ou rode `ollama serve` |
| `ollama` sem modelos | Nenhum modelo baixado | `ollama pull qwen3:4b-instruct-2507-q4_K_M` (veja "Qual modelo usar" no guia do usuário) |
| `ollama` com erro "modelo não instalado" | O modelo padrão, ou o de `JARVIS_LLM_MODEL`, não foi baixado | Rode o `ollama pull` indicado |
| `tts_voice` com aviso "ainda não baixada" | Normal antes do primeiro uso | Rode `uv run jarvis-tts-test`, que baixa e testa a voz |
| `jarvis-tts-test` diz "Não foi possível baixar a voz" | Sem internet, ou nome de voz errado | Confira a conexão e o nome (`pt_BR-cadu-medium`) |
| A voz sai cortada ou com chiado | Arquivo da voz corrompido | Apague a pasta da voz em `data/models/piper` e rode o teste de novo |
| `jarvis-chat` mostra `(pensando…)` e demora dezenas de segundos | O modelo sempre raciocina | Use um modelo sem raciocínio obrigatório (veja "Qual modelo usar" no guia do usuário) |
| `jarvis-chat` diz que o Ollama demorou demais | Primeira carga do modelo ou VRAM cheia | Tente de novo; se repetir, use um modelo menor |
| `stt_cuda`: "faltam cuBLAS/cuDNN" | Bibliotecas CUDA não instaladas | `uv sync` (sem `--no-group cuda`) |
| `jarvis-stt-test` diz "a GPU falhou; usando CPU" | Driver antigo ou DLL ausente | Atualize o driver NVIDIA e rode `uv sync`; o aviso acima da saída mostra o erro |
| Download do modelo lento ou travado | Primeira execução baixa de 0,5 a 1,6 GB do Hugging Face | Aguarde; os modelos ficam em `data\models\whisper` |
| `jarvis-talk` avisa "Microfone 'X' não encontrado; usando o padrão" | Nome diferente do mostrado pelo Windows | Copie o nome exato de `uv run jarvis-mic-test --list` para `JARVIS_AUDIO_INPUT_DEVICE` |
| `jarvis-talk` diz "Não captei nenhum som" | Microfone mudo ou bloqueado pela privacidade do Windows | Rode `uv run jarvis-mic-test` e siga o diagnóstico |
| A interface não conecta e o log mostra "origin not allowed" | A interface roda em outro endereço | Adicione o endereço em `JARVIS_ALLOWED_ORIGINS`, por exemplo `["http://localhost:3000"]` |
| `Invalid host header` (400) | Acesso por um nome que não é `127.0.0.1` nem `localhost` | Use `http://127.0.0.1:8765`; outros nomes só em `JARVIS_ALLOWED_HOSTS`, conscientemente |
| http://127.0.0.1:8765 mostra "A interface do Jarvis ainda não foi compilada" | `frontend\dist` não existe | Compile a interface (seção 2) e reinicie o `uv run jarvis` |
| `npm : The term 'npm' is not recognized` | Node.js não instalado, ou o PowerShell foi aberto antes da instalação | Instale o Node.js LTS (seção 1), **feche e reabra** o PowerShell e confira com `node --version` |
| `npm.ps1 cannot be loaded because running scripts is disabled` | Política de execução do PowerShell bloqueia scripts | Use `npm.cmd` no lugar de `npm` (ex.: `npm.cmd ci`), sem mudar a política do sistema |
| `npm ci` falha com `EBADENGINE` | Node.js antigo | Instale o Node.js LTS (22.22 ou mais novo) |
| A interface mostra "Desconectado" o tempo todo | O `uv run jarvis` não está rodando, ou foi aberta em outro endereço | Inicie o Jarvis e use exatamente http://127.0.0.1:8765 |
| `Python 3.13 não suportado` | Python do sistema usado | Use sempre `uv run ...`, que usa o 3.12 do projeto |
| Script bloqueado pela política de execução | Execução de scripts desativada | Os comandos `uv run` não precisam de `.ps1`; não altere a política |

## 7. Desenvolvimento

```powershell
uv run pytest
uv run ruff check .
uv run ruff format .
uv run mypy
uv run python scripts/fetch_references.py
```
