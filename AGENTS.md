# Regras do projeto (leia antes de qualquer tarefa)

## Dependências
- NUNCA rode pip install de um pacote sem antes confirmar que ele existe no PyPI (pip index versions <pacote> ou pypi.org/project/<pacote>). Se não existir, pare e me avise.
- Não adicione dependência nova sem me avisar e justificar. Prefira a biblioteca padrão.
- Fixe versões no requirements.txt (pacote==x.y.z) usando as versões realmente instaladas (pip freeze).
- Python 3.11 ou superior. Antes de usar uma função de biblioteca, verifique a assinatura real no código instalado (help() ou o source). Não confie na memória: APIs mudam e você pode estar lembrando de uma versão antiga.

## Código
- Sem except vazio, sem "except: pass", sem engolir erro. Capture exceções específicas, registre com logging e decida: repetir, pular ou abortar.
- Toda chamada de rede (requests) precisa de timeout e tratamento de status HTTP.
- Segredos só em variáveis de ambiente (.env). Nunca no código, nunca em log. .env no .gitignore.
- Nada de eval, exec, shell=True, pickle de fonte externa ou SQL montado com f-string.
- Nada de argumento mutável como valor padrão. Use with para abrir arquivos e informe encoding="utf-8".
- Use logging, não print, exceto na saída final da CLI.
- Evite datetime.utcnow() (deprecated): use datetime.now(timezone.utc).
- Type hints em funções públicas.

## Simplicidade
- Faça o mínimo que a tarefa pede. Sem classes, camadas ou abstrações que eu não pedi. Se for criar uma abstração, explique por quê em uma frase.
- Não duplique lógica: se já existe função parecida, reutilize.
- Não refatore código que não faz parte da tarefa.

## Testes
- Todo teste precisa de asserts sobre comportamento real (entrada → saída esperada), incluindo casos de erro.
- Chamadas à API do LLM e à rede devem ser mockadas nos testes. Nunca teste só que "a função existe" ou "não deu erro".
- Rode pytest, ruff check e bandit -r src antes de dizer que terminou, e mostre a saída.

## Processo
- Trabalhe em fases pequenas. Ao terminar cada fase, rode tudo, resuma o que mudou e PARE esperando minha aprovação.
- Seja consistente com decisões anteriores (nomes, estrutura, estilo). Se algo conflitar, pergunte.
- Se não tiver certeza de algo (endpoint, parâmetro, formato), faça uma requisição real ou leia a documentação. Não invente.