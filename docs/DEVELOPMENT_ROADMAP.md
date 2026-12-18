# Roteiro de Desenvolvimento

Princípio: cada marco entrega algo **funcionando e testado**. Um sistema pequeno que funciona vale
mais que uma arquitetura enorme e inacabada.

## M0 · Pesquisa e Fundação: ✅ concluído (aguardando sua validação)

- [x] Ambiente, repositório alvo e 7 repositórios de referência inspecionados; licenças e commits registrados
- [x] Documentação: pesquisa, arquitetura, decisões, segurança, roteiro, terceiros, instalação
- [x] Projeto Python reproduzível (`uv`, `uv.lock`, Python 3.12)
- [x] Backend mínimo: config validada, logging estruturado, middlewares de segurança, `/api/health`
- [x] `jarvis-doctor`: diagnóstico de GPU, CUDA, áudio e Ollama para rodar no Windows
- [x] CI (Windows + Ubuntu): lint, tipos e testes
- [x] **Você:** rodar `uv run jarvis-doctor --json` no notebook de desenvolvimento
- [ ] **Você:** rodar o mesmo diagnóstico no desktop (RTX 5060 Ti)
- [ ] **Você:** instalar o Ollama no notebook e baixar um modelo pequeno
- [ ] **Você:** escolher a licença (TD-12)

**Aceite:** arquitetura documentada, setup reproduzível e repositório limpo.

## M1 · Primeira Conversa Local

Sequência proposta (cada passo testado antes do próximo):

1. **Áudio:** listar e escolher dispositivos, capturar com push-to-talk, medir o nível real, tocar
   áudio. Teste de microfone na interface.
   - [x] Serviço de áudio, `GET /api/audio/devices` e `jarvis-mic-test` (testados com backend falso)
   - [x] Validado no notebook (nível do microfone e reprodução)
   - [ ] Validado no desktop
   - [ ] Teste de microfone na interface (junto com o passo 6)
2. **STT:** provider faster-whisper, benchmark de modelos em pt-BR e escolha do modelo padrão.
   Fallback para CPU.
   - [x] Motor com detecção de GPU, fallback para CPU e `jarvis-stt-test` (testados com modelo falso)
   - [x] Transcrição real no notebook (RTX 3060, 5 s de fala, frase exata nos dois modelos):
     `small` float16 levou 1,30 s (RTF 0,26); `large-v3-turbo` float16 levou 0,56 s (RTF 0,11).
     O turbo é mais rápido porque tem 4 camadas no decodificador, contra 12 do small.
   - [ ] Benchmark no desktop com o mesmo áudio e escolha do modelo padrão
3. **LLM:** provider Ollama com streaming e seleção do modelo entre os instalados.
   - [x] Provider Ollama, instruções em pt-BR, histórico limitado e `jarvis-chat` (testados com
     servidor Ollama simulado)
   - [x] Primeira conversa real no notebook: `qwen3:4b` respondeu certo em pt-BR, mas raciocinou
     por 108 s antes (cerca de 3.500 tokens, a 32 tokens/s). Raciocínio agora separado da resposta.
   - [x] Conversa com `qwen3:4b-instruct-2507-q4_K_M` no notebook: memória da conversa, data e hora certas,
     admite não ter internet; primeira palavra entre 0,4 e 1,6 s, 26 a 37 tokens/s. Um caso de
     10,5 s sem causa confirmada: a leitura do pedido agora é medida para investigar.
   - [x] Modelo padrão: `qwen3:4b-instruct-2507-q4_K_M`
   - [ ] Desktop (16 GB): avaliar um modelo maior com o mesmo teste
4. **TTS:** provider Piper (voz pt-BR), síntese por frase e reprodução com interrupção.
   - [x] Motor Piper, vozes fixadas por commit, frases em streaming, fala com interrupção,
     `jarvis-tts-test` e `jarvis-chat --speak` (testados com fakes e com o Piper real)
   - [x] Piper real no ambiente de desenvolvimento: 30x mais rápido que a fala na CPU; primeira
     fala logo após a primeira frase da resposta
   - [x] Vozes comparadas pelo Whisper (inteligibilidade): cadu e faber empatam, jeff é a pior
   - [ ] Teste de audição no notebook e escolha da voz
   - [x] `jarvis-tts-test` no notebook: síntese 20x mais rápida que a fala (fator 0,05), som no
     headset
   - [x] `jarvis-chat --speak` no notebook: a 1ª tentativa falhou ao tocar a fala (PortAudio usado
     de várias threads). Depois da correção: primeira fala entre 0,40 e 0,80 s depois da pergunta;
     IA a 83–88 tokens/s e primeira palavra entre 0,22 e 0,34 s
   - [x] Honestidade sobre o que o Jarvis acessa: ele disse ler arquivos (falso). Instruções
     corrigidas e confirmadas no notebook: recusa listar programas abertos e executar funções
5. **Orquestrador:** máquina de estados e eventos via WebSocket.
   - [x] Máquina de estados (`carregando → pronto → ouvindo → transcrevendo → pensando → falando`),
     comandos serializados, interrupção ao falar por cima (*barge-in*), limite de gravação, e
     funcionamento parcial (sem microfone, responde por texto; sem voz, só escreve; sem Ollama,
     tenta de novo na próxima pergunta). Testada com fakes
   - [x] WebSocket `/api/ws` com `Host` e `Origin` validados, token por inicialização, limites de
     tamanho, de conexões e de comandos inválidos; testado também no servidor real (uvicorn)
   - [x] `jarvis-talk`: o ciclo completo no terminal
   - [x] Motores reais juntos no ambiente de desenvolvimento: a pergunta falada pelo Piper foi
     transcrita pelo Whisper e respondida e falada pelo orquestrador
   - [x] `jarvis-talk` no notebook, 6 perguntas por voz transcritas corretamente: primeira
     palavra entre 0,06 e 0,07 s, 86 a 92 tokens/s, primeira fala entre 0,33 e 0,85 s depois de
     parar de gravar
   - [ ] Interrupção (Enter durante a fala) e memória da conversa conferidas no notebook
   - Limites vistos no teste, para os próximos passos: contas faladas são ambíguas e o modelo
     pequeno erra contas (calculadora como ferramenta no M5); ele não sabe converter fuso horário
     (falta o fuso no contexto) nem conhece a própria voz (sotaque)
6. **Interface React:** painel (status do assistente, microfone, dispositivos, modelo, GPU, conversa,
   controle de voz, atividade) com tema escuro próprio.
   - [x] Interface em `frontend/` (React 19, TypeScript, Vite) servida pelo backend em
     http://127.0.0.1:8765 com CSP estrita; `GET /api/system` com o uso da GPU
   - [x] Botão de falar (toque para alternar, segurar para falar, Espaço), pergunta escrita,
     cancelar, esquecer conversa, medidor do microfone real, painel do sistema e atividade
   - [x] 37 testes do frontend (estado, conexão, botão, tela) e teste de contrato do protocolo
     entre Python e TypeScript; percorrida no Chromium contra o servidor real, sem erros no
     console nem violações de CSP
   - [ ] Validada no notebook com microfone, voz e GPU reais
7. **Troca de voz com o Jarvis rodando** (pedido do usuário depois de testar a interface).
   - [x] Catálogo de vozes em português (Brasil e Portugal), baixadas sob demanda do commit
     fixado; troca em segundo plano que vale na próxima resposta; velocidade e pausa entre
     frases; frase de exemplo; escolha salva em `data/preferences.json`
   - [x] Testado com vozes reais (Cadu, Faber e Tugão baixadas e trocadas pela interface no
     Chromium; a resposta pedida durante o download saiu na voz antiga) e reiniciando o servidor
   - [ ] Validada no notebook, ouvindo as vozes
8. **Avaliação do Kokoro** como segundo TTS (teste de audição), entrando no mesmo catálogo.

### Próximos passos pedidos pelo usuário (ordem proposta)

1. **Círculo animado na interface:** segue o volume real da voz do Jarvis enquanto fala, pulsa a
   cada trecho gerado enquanto pensa e segue o microfone enquanto ouve.
2. **Chamar pelo nome (wake word)**, puxado do M4: openWakeWord ("hey jarvis" e, depois, "Jarvis"
   treinado) e detecção do fim da fala com o VAD Silero que já vem no faster-whisper.
3. **Bandeja do Windows e barra no topo da tela** (estilo "ilha"), como um cliente a mais do
   mesmo WebSocket. Tecnologia proposta: PySide6 (a decidir com o usuário; alternativa Tauri).

**Aceite:** apertar o botão, falar em português, ver a transcrição e a resposta e **ouvir** a
resposta, tudo sem nuvem.

## M2 · Memória Persistente

SQLite e Alembic; conversas salvas; preferências; ver, editar e apagar memória; histórico na
interface; **autenticação local (Argon2id) e papéis**. A autenticação vem aqui, antes de qualquer
dado persistente sensível.

**Aceite:** o assistente recupera contexto armazenado e autorizado.

## M3 · Base de Conhecimento

Upload validado de PDF, TXT, MD, DOCX e HTML; extração, divisão em trechos (chunks) e embeddings
locais (Ollama); busca vetorial; RAG com **citações verificáveis**; gestão de documentos;
mitigação de prompt injection.

**Aceite:** perguntas sobre documentos enviados com fontes verificáveis.

## M4 · Voz Avançada

VAD; wake word local ("hey jarvis" e, depois, "Jarvis" treinado); interrupção por voz (barge-in);
TTS em streaming; configurações de voz e áudio.

**Aceite:** ativar o Jarvis sem as mãos e conversar com naturalidade.

## M5 · Ferramentas e Automação

Registro de ferramentas (schema, permissão, risco, timeout, auditoria); ferramentas só leitura do
sistema; integrações configuráveis; Home Assistant opcional.

**Aceite:** executa apenas operações autorizadas e registra todas.

## M6 · Compatibilidade com Nuvem

Provedor de LLM externo opcional, com aviso; configuração remota segura; migração para PostgreSQL;
backup e restauração; documentação de deploy com HTTPS.

**Aceite:** o backend migra sem reescrever o núcleo.

## M7 · Pesquisa de Integração com o Echo Dot

Plano: o Jarvis expõe Wyoming (STT e TTS) e chat estilo OpenAI; o Echo Dot 4 com TECHO5 vira
satélite. Inclui: estudar o repasse de *tool calls* que o TECHO5 espera; mapear os riscos de
hardware (solda, pad de 12 V, somente 2 unidades testadas); plano de recuperação.
**Nenhuma gravação de firmware sem sua aprovação explícita.**

**Aceite:** plano de integração documentado e validado tecnicamente.
