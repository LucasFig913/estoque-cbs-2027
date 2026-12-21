from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm
from django.core.management.base import BaseCommand, CommandError
from getpass import getpass


class Command(BaseCommand):
    help = "Cria uma conta comum para posterior vinculação a uma empresa."

    def add_arguments(self, parser):
        parser.add_argument("username", help="Nome de usuário")

    def handle(self, *args, **options):
        username = options["username"]
        if get_user_model().objects.filter(username=username).exists():
            raise CommandError("Usuário já existe.")
        form = UserCreationForm({"username": username, "password1": getpass("Senha: "),
                                 "password2": getpass("Repita a senha: ")})
        if not form.is_valid():
            raise CommandError(form.errors.as_text())
        user = form.save()
        self.stdout.write(self.style.SUCCESS(f"Conta {user.username} criada."))
