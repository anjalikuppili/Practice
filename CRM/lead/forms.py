from django import forms
from .models import Lead  
from add_employee.models import Employee


class LeadsForm(forms.ModelForm):
    employee = forms.ModelChoiceField(
        queryset=Employee.objects.exclude(role__iexact="admin"),
        widget=forms.Select(attrs={'class': 'form-control'}),
        empty_label="Select Employee"
    )

    class Meta:
        model = Lead
        fields = [
            'lead_name',
            'employee',
            'client_name',
            'client_mail',
            'client_number',
            'source',
            'status',
            'branch',
            'service_interested',
            'contact_details',
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['employee'].label_from_instance = (
            lambda obj: f"{obj.first_name} {obj.last_name}".strip()
        )


from django import forms
from .models import LeadChat

class ChatForm(forms.ModelForm):
    class Meta:
        model = LeadChat
        fields = ['message']
        widgets = {
            'message': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Type your message...'}),
        }
