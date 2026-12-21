# Conciliação de estoque e CBS

A conferência de inventário abre vazia. Escolha a sua planilha. O código do site lê o arquivo na memória do navegador e gera os relatórios no dispositivo. [Abrir no GitHub Pages](https://lucasfig913.github.io/estoque-cbs-2027/)

## Conferência no navegador

1. Escolha um XLSX, CSV ou TSV.
2. Confira a aba e as colunas detectadas. Ajuste o mapeamento quando os nomes forem diferentes.
3. Nas planilhas com **Inventário** e **Memória de cálculo**, selecione o modo de duas abas para cruzar os registros pelo número sequencial.
4. Confira o total, as linhas sinalizadas e a referência de cada registro. Baixe o CSV dos registros ou das pendências.

O cálculo usa aritmética decimal e arredonda os valores de estoque na linha. Os avisos indicam o que deve ser investigado. Para itens com a mesma nota, o XML e o número do item identificam a compra que pode sustentar o saldo. O arquivo fica na sessão atual da página. Baixe os resultados antes de fechar a aba.

## Aplicação de escritório

A aplicação Django opera localmente, com autenticação, acesso por empresa, versões de inventário, originais privados e revisão. O repositório também contém o motor em Python para alocação e simulação fiscal. O uso da EFD-Contribuições e do Programa Gerador de Escrituração permanece no processo oficial do escritório. [Limites do GitHub Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/what-is-github-pages)

Em ambiente de desenvolvimento, instale as dependências, aplique as migrações e inicie o servidor local.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver 127.0.0.1:8000
```

Entre com o usuário recém-criado e cadastre a empresa e seus estabelecimentos. Crie as contas da equipe com `python manage.py criar_usuario NOME_DE_USUARIO` e vincule cada uma à empresa como operador ou revisor. Em Compose, execute o mesmo comando com `docker compose exec web` antes de `python`. [Abrir aplicação local](http://127.0.0.1:8000/)

## Instalação local com PostgreSQL

Defina `POSTGRES_PASSWORD` e `DJANGO_SECRET_KEY` no ambiente ou em um arquivo `.env` privado. Use valores distintos gerados para a instalação. O Compose publica a aplicação apenas no endereço de loopback.

```sh
docker compose config --quiet
docker compose up -d --build
docker compose exec web python manage.py createsuperuser
```

Os volumes `postgres_data` e `private_media` guardam o banco e os originais. Inclua ambos na política de cópia e restauração do escritório. Para acesso remoto, configure HTTPS e a rede autorizada antes de expor o serviço.

## Validação

```sh
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test tests
node --test tests/browser.test.mjs
```

A publicação usa a pasta `docs` da branch `main`. Mantenha arquivos de clientes, banco de dados, relatórios, originais e segredos apenas no ambiente controlado pelo escritório.

## Escopo desta versão

| Disponível | Etapa de implantação |
| --- | --- |
| GitHub Pages | Importação, conferência aritmética, agrupamento de avisos e exportação de CSV pelo navegador. |
| Aplicação local | Empresas, estabelecimentos, versões de inventário, XML de NF-e, vínculo documentado, revisão, trilha de auditoria e prévia interna de agrupamentos nacionais. |
| Módulos auxiliares locais | Leitura do Bloco H e conciliação por movimentos normalizados, disponíveis para uso em linha de comando. |

A homologação do PGE, a integração com exportações específicas do Omie, a apuração de operações especiais e o fluxo completo de apropriação e uso de parcelas ainda precisam de validação e implantação. Use a prévia como subsídio ao contador responsável.

### Bloco H e movimentos

As ferramentas de linha de comando leem os arquivos locais e imprimem o resultado em JSON.

```sh
python -m cbs_core bloco-h --help
python -m cbs_core movimentos --help
```

O Bloco H pode ser filtrado por data e motivo do inventário. A conciliação de movimentos recebe duas posições de estoque e os eventos do intervalo. O CSV das posições contém `establishment,product,variant,unit,quantity`. O dos movimentos contém `date,id,kind,establishment,product,variant,unit,quantity,transfer_id`. Use data ISO e quantidade decimal com ponto. Mapeie os cabeçalhos do ERP para esse formato antes de importar. As transferências exigem saída e entrada identificadas pelo mesmo `transfer_id`.

## Referências para a apuração

- Crédito presumido e critérios de utilização. [Lei Complementar 214/2025, arts. 381 a 383](https://www.planalto.gov.br/ccivil_03/leis/lcp/lcp214.htm)
- Inventário, memória, custo e devoluções. [Decreto 12.955/2026](https://www.planalto.gov.br/ccivil_03/_ato2023-2026/2026/decreto/d12955.htm) e [Decreto 13.194/2026](https://www.planalto.gov.br/ccivil_03/_ato2023-2026/2026/decreto/d13194.htm)
- Escrituração do estoque de abertura e geração do registro 1980. [Nota Técnica EFD-Contribuições 013/2026](https://www.gov.br/sped/pt-br/assuntos/escrituracoes-digitais/efd-contribuicoes/documentos-tecnicos/nota-tecnica-013_2026-alteracoes-efd-contribuicoes-para-rtc-2027.pdf)
