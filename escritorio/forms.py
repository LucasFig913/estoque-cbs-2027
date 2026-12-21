from decimal import Decimal
from django import forms


class CompanyForm(forms.Form):
    name = forms.CharField(label="Razão social", max_length=200)


class EstablishmentForm(forms.Form):
    name = forms.CharField(label="Nome do estabelecimento", max_length=200)
    cnpj = forms.CharField(label="CNPJ", max_length=18)

    def clean_cnpj(self):
        import re
        value = self.cleaned_data["cnpj"].upper()
        if not re.fullmatch(r"[A-Z0-9./-]+", value):
            raise forms.ValidationError("Informe um CNPJ válido.")
        value = re.sub(r"[./-]", "", value)
        if not re.fullmatch(r"[A-Z0-9]{14}", value):
            raise forms.ValidationError("Informe 14 caracteres alfanuméricos.")
        return value


class MemberForm(forms.Form):
    username = forms.CharField(label="Usuário existente", max_length=150)
    role = forms.ChoiceField(label="Perfil", choices=[("operador", "Operador"), ("revisor", "Revisor"),
                                                     ("admin", "Administrador")])


class InventoryForm(forms.Form):
    file = forms.FileField(label="Planilha CSV, XLS ou XLSX")
    position_date = forms.DateField(label="Data da posição", required=False, widget=forms.DateInput(attrs={"type": "date"}))
    sheet = forms.CharField(label="Aba, se necessária", required=False, max_length=200)


class DocumentForm(forms.Form):
    file = forms.FileField(label="XML da NF-e")


BOOL_CHOICES = [("", "Desconhecido"), ("false", "Não"), ("true", "Sim")]


class ProposalForm(forms.Form):
    origin = forms.ChoiceField(label="Origem", choices=[("desconhecida", "Desconhecida"),
        ("nacional", "Nacional"), ("importacao_direta", "Importação direta")])
    regime = forms.ChoiceField(label="Regime", choices=[("desconhecido", "Desconhecido"),
        ("cumulativo", "Cumulativo"), ("misto", "Misto"), ("nao_cumulativo", "Não cumulativo"), ("art_381_confirmado", "Art. 381 confirmado")])
    eligible_fraction = forms.DecimalField(label="Fração elegível (0 a 1)", required=False,
        min_value=Decimal(0), max_value=Decimal(1), max_digits=12, decimal_places=8)
    previously_credited = forms.ChoiceField(label="Crédito anterior", choices=BOOL_CHOICES, required=False)
    forbidden = forms.ChoiceField(label="Vedação", choices=BOOL_CHOICES, required=False)
    direct_import_proof = forms.BooleanField(label="Importação direta comprovada", required=False)
    pis_importacao = forms.DecimalField(label="PIS-Importação comprovado", required=False, min_value=0, max_digits=24, decimal_places=8)
    cofins_importacao = forms.DecimalField(label="Cofins-Importação comprovada", required=False, min_value=0, max_digits=24, decimal_places=8)
    adicional_vedado = forms.DecimalField(label="Adicional vedado", required=False, min_value=0, max_digits=24, decimal_places=8)
    evidence = forms.CharField(label="Evidências e fundamento", widget=forms.Textarea, required=True)

    def clean(self):
        data = super().clean()
        if data.get("regime") == "misto" and data.get("eligible_fraction") is None:
            self.add_error("eligible_fraction", "Informe a fração documentada.")
        if data.get("origin") == "importacao_direta" and data.get("direct_import_proof"):
            keys = ("pis_importacao", "cofins_importacao", "adicional_vedado")
            if any(data.get(k) is None for k in keys):
                raise forms.ValidationError("Informe os três componentes comprovados, inclusive zeros.")
            if data["adicional_vedado"] > data["pis_importacao"] + data["cofins_importacao"]:
                raise forms.ValidationError("O adicional vedado excede os componentes.")
        return data

    def clean_previously_credited(self):
        return {"": None, "false": False, "true": True}[self.cleaned_data["previously_credited"]]

    def clean_forbidden(self):
        return {"": None, "false": False, "true": True}[self.cleaned_data["forbidden"]]


class LinkForm(forms.Form):
    invoice = forms.ModelChoiceField(label="Item da NF-e", queryset=None)
    quantity = forms.DecimalField(label="Quantidade vinculada", min_value=Decimal("0.00000001"), max_digits=28, decimal_places=8)
    evidence = forms.CharField(label="Evidência do vínculo", widget=forms.Textarea)


class ReviewForm(forms.Form):
    decision = forms.ChoiceField(label="Decisão", choices=[("aprovar", "Aprovar revisão"), ("devolver", "Devolver para ajuste")])
    note = forms.CharField(label="Fundamento da revisão", widget=forms.Textarea)
    verified = forms.BooleanField(label="Conferi os documentos e sua autenticidade por fonte independente", required=False)
