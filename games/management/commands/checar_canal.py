"""Diz, em portugues claro, se o channel layer esta funcionando.

O channel layer e o "mural" que permite uma conexao WebSocket avisar as outras.
Sem ele, a sala de espera nao consegue atualizar a tela do host quando um
jogador entra. Rodar: python manage.py checar_canal
"""

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = 'Verifica se o channel layer (Redis ou memoria) esta funcionando.'

    def handle(self, *args, **options):
        ok = self.style.SUCCESS
        erro = self.style.ERROR
        aviso = self.style.WARNING

        layer = get_channel_layer()
        if layer is None:
            self.stdout.write(erro('CHANNEL_LAYERS nao esta configurado nas settings.'))
            return

        nome = type(layer).__name__
        self.stdout.write(f'Camada em uso: {nome}')

        if 'InMemory' in nome:
            self.stdout.write(aviso(
                '  Esta e a camada EM MEMORIA. Funciona para desenvolver com\n'
                '  runserver (processo unico), mas nao serve para producao:\n'
                '  cada processo teria seu proprio mural e as mensagens nao\n'
                '  atravessariam de um para o outro.'
            ))
        else:
            hosts = layer.hosts if hasattr(layer, 'hosts') else '?'
            self.stdout.write(f'  Endereco configurado: {hosts}')

        # O teste de verdade: uma conexao manda, outras duas recebem, e quem
        # saiu do grupo para de receber. E exatamente o que a sala de espera faz.
        self.stdout.write('\nTestando o mural...')
        try:
            resultado = self._cenario(layer)
        except Exception as e:
            self.stdout.write(erro(f'  FALHOU ao falar com a camada: {e}'))
            self.stdout.write(aviso(
                '\n  Se a camada e Redis, provavelmente ele nao esta rodando.\n'
                '  Suba com:\n'
                '    /c/redis/redis-server.exe --port 6379 --bind 127.0.0.1 '
                '--save "" --appendonly no &'
            ))
            return

        recebidas, apos_sair = resultado

        self._linha('duas conexoes na mesma sala receberam a mensagem',
                    len(recebidas) == 2)
        self._linha('a mensagem chegou com o conteudo certo',
                    all(m.get('quem') == 'Ana' for m in recebidas))
        self._linha('quem saiu da sala parou de receber',
                    apos_sair.get('quem') == 'Bruno')

        self.stdout.write(ok('\nO channel layer esta funcionando. '
                             'A sala de espera do Passo 10 tem o que precisa.'))

    def _linha(self, texto, condicao):
        marca = self.style.SUCCESS('  ok  ') if condicao else self.style.ERROR(' FALHA')
        self.stdout.write(f'{marca} {texto}')

    @staticmethod
    def _cenario(layer):
        @async_to_sync
        async def rodar():
            sala = 'checagem_canal'
            await layer.group_add(sala, 'conexao_host')
            await layer.group_add(sala, 'conexao_jogador')

            await layer.group_send(sala, {'type': 'teste.msg', 'quem': 'Ana'})
            recebidas = [
                await layer.receive('conexao_host'),
                await layer.receive('conexao_jogador'),
            ]

            await layer.group_discard(sala, 'conexao_jogador')
            await layer.group_send(sala, {'type': 'teste.msg', 'quem': 'Bruno'})
            apos_sair = await layer.receive('conexao_host')

            return recebidas, apos_sair

        return rodar()
