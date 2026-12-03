from datetime import datetime

from ajax_select import make_ajax_field
from ajax_select.admin import AjaxSelectAdmin
from django.contrib import admin
from django.forms import ModelForm, ValidationError
from django.urls import reverse
from django.utils.html import format_html
from import_export.admin import ImportExportModelAdmin

from src.app.admin.issue import LetterIssueInline
from src.app.models.letter import Letter
from src.app.models.person import WorkflowStage
from src.app.models.prison import Prison
from src.app.utils import render_address_template


class LetterAdminForm(ModelForm):
    class Meta:
        model = Letter
        fields = [
            "person",
            "postmark_date",
            "stage1_complete_date",
            "workflow_stage",
            "counts_against_last_served",
            "notes",
        ]

    person = make_ajax_field(Letter, "person", "person_channel")

    def clean_person(self):
        if person := self.cleaned_data.get("person"):
            if person.current_prison:
                return person
            else:
                raise ValidationError(
                    f"Adding a person to a letter requires that person to have a current_prison. Please add current prison value to {person.inmate_number} {person.full_name} to create/update this letter."
                )
        raise ValidationError("You must add a person to create or update a letter.")


class LetterAdmin(ImportExportModelAdmin, AjaxSelectAdmin):  # type: ignore
    form = LetterAdminForm
    list_display = (
        "letter_name",
        "workflow_stage",
        "postmark_date",
        "eligibility",
        "open_issues",
        "person_current_prison",
        "restrictions",
        "stage1_complete_date",
        "fulfilled_date",
        "prison_sent_to_list_display",
        "prison_mailing_address",
        "person_list_display",
        "created_by",
        "created_date",
        "modified_date",
    )
    list_filter = (
        "workflow_stage",
        "prison_sent_to",
        "fulfilled_date",
    )
    list_display_links = ("letter_name",)
    search_fields = (
        "person__last_name",
        "person__first_name",
        "person__inmate_number",
    )
    readonly_fields = (
        "created_date",
        "created_by",
        "stage1_complete_date",
    )
    fields = (
        "person",
        "postmark_date",
        "stage1_complete_date",
        "workflow_stage",
        "counts_against_last_served",
        "notes",
    )
    actions = ("move_to_fulfilled", "move_to_stage1_complete", "move_to_discarded")
    inlines = [LetterIssueInline]

    list_per_page = 25

    def eligibility(self, letter: Letter) -> str:
        if not letter.person:
            return ""
        return letter.person.get_eligibility_str()

    def letter_name(self, letter: Letter) -> str:
        if not letter.person:
            return f"NO PERSON - {letter.postmark_date}"
        return f"{letter.person.inmate_number} | {letter.person.last_name}, {letter.person.first_name} - {letter.postmark_date}"

    def person_list_display(self, letter: Letter) -> str:
        if not letter.person:
            return ""
        link = reverse("admin:app_person_change", kwargs={"object_id": letter.person.id})
        return format_html("<a href={}>{}</a>", link, letter.person.last_name)

    setattr(person_list_display, "admin_order_field", "person__last_name")
    setattr(person_list_display, "short_description", "Person")

    def person_current_prison(self, letter: Letter) -> Prison | None:
        return letter.person.current_prison if letter.person else None

    def restrictions(self, letter: Letter) -> str:
        if letter.person and letter.person.current_prison:
            return letter.person.current_prison.restrictions
        return ""

    def prison_sent_to_list_display(self, letter: Letter) -> str:
        if not letter.prison_sent_to:
            return ""
        link = reverse("admin:app_prison_change", kwargs={"object_id": letter.prison_sent_to.id})
        return format_html("<a href={}>{}</a>", link, letter.prison_sent_to)

    @admin.action(description="Mark selected letters as Stage 1 Complete")
    def move_to_stage1_complete(self, request, queryset):
        queryset.update(
            fulfilled_date=None,
            workflow_stage=WorkflowStage.STAGE1_COMPLETE,
        )

    @admin.action(description="Mark selected letters as Fulfilled")
    def move_to_fulfilled(self, request, queryset):
        """
        WorkflowStage.FULFILLED turned off in form, only available via this admin action.
        """
        change = []
        for letter in queryset:
            if not letter.person:
                link = reverse("admin:app_letter_change", query=[("id", letter.id)])
                self.message_user(
                    request,
                    format_html(
                        "Letter <a href={} data-popup='yes'>{} - {}</a> not changed. There needs to be a person assigned to the letter for this operation.",
                        link,
                        letter.id,
                        self.letter_name(letter),
                    ),
                )
                continue
            else:
                change.append(letter.id)
                letter.prison_sent_to = letter.person.current_prison
                letter.save()
        # TODO: make things tz aware
        # TODO: can the change logic be abstracted and shared with save_model?
        queryset.filter(id__in=change).update(
            fulfilled_date=datetime.now(), workflow_stage=WorkflowStage.FULFILLED
        )

    @admin.action(description="Mark selected letters as Discarded")
    def move_to_discarded(self, request, queryset):
        change = []
        for letter in queryset:
            if letter.workflow_stage == WorkflowStage.FULFILLED:
                link = reverse("admin:app_letter_changelist", query=[("id", letter.id)])
                self.message_user(
                    request,
                    format_html(
                        "Cannot mark Fulfilled letter as Discarded. Letter <a href={}>{} - {}</a> not changed.",
                        link,
                        letter.id,
                        self.letter_name(letter),
                    ),
                )
            else:
                change.append(letter.id)
        queryset.filter(id__in=change).update(workflow_stage=WorkflowStage.DISCARDED)

    def prison_mailing_address(self, letter: Letter):
        if not letter.person or not letter.person.current_prison:
            return
        if letter.person.current_prison.prison_type == Prison.Types.SCI:
            return
        curr_prison = letter.person.current_prison
        # TODO: wrong
        # this suppresses county/city ID numbers (which may be incorrect)
        # unhandled case: some county prisoners do have correct IDs
        if curr_prison.prison_type in (Prison.Types.COUNTY, Prison.Types.CITY):
            inmate_number = None
        else:
            inmate_number = letter.person.inmate_number

        headers = [
            letter.person.name_str,
            inmate_number,
            curr_prison.name,
        ]
        if curr_prison.additional_mailing_headers:
            headers.append(curr_prison.additional_mailing_headers)
        return render_address_template(
            headers,
            curr_prison.mailing_address,
            curr_prison.mailing_city,
            curr_prison.mailing_state,
            curr_prison.mailing_zipcode,
        )

    def save_model(self, request, obj, form, change):
        """
        Sets created_by/modified_by data.
        On workflow_stage set to STAGE1_COMPLETE, sets prison_requested_from.
        On workflow_stage change to FULFILLED, sets fulfilled_date and prison_sent_to.
        """
        if not obj.pk:
            obj.created_by = request.user
            if obj.workflow_stage == WorkflowStage.STAGE1_COMPLETE:
                obj.prison_requested_from = obj.person.current_prison
        else:
            obj.modified_by = request.user
            obj.modified_date = datetime.now()
        if "workflow_stage" in form.changed_data:
            if form.cleaned_data.get("workflow_stage") == WorkflowStage.FULFILLED:
                person = form.cleaned_data.get("person")
                if not person.current_prison:
                    if (
                        "status" in form.changed_data
                        and form.changed_data["status"] != WorkflowStage.DISCARDED
                    ):
                        self.message_user(
                            request,
                            format_html(
                                "Cannot change status of letter {}; person {} does not have a current prison.",
                                obj.id,
                                person.name_str,
                            ),
                        )
                obj.prison_sent_to = obj.person.current_prison
                obj.fulfilled_date = datetime.now()
        super().save_model(request, obj, form, change)
