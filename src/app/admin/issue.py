from datetime import datetime
from typing import TYPE_CHECKING

from ajax_select import make_ajax_field
from django import forms
from django.contrib import admin
from django.db import models
from django.forms import ModelForm
from django.urls import reverse
from django.utils.html import format_html

from src.app.models.issue import LetterIssue, PersonIssue

if TYPE_CHECKING:
    pass


class PersonIssueAdminForm(ModelForm):
    class Meta:
        model = PersonIssue
        fields = ("person", "additional_note", "resolved", "resolved_note")

    person = make_ajax_field(PersonIssue, "person", "person_channel")


class LetterIssueAdminForm(ModelForm):
    class Meta:
        model = LetterIssue
        fields = ("letter", "issue", "return_type", "additional_note", "resolved", "resolved_note")

    letter = make_ajax_field(LetterIssue, "letter", "letter_channel")


class IssueAdmin(admin.ModelAdmin):
    class Meta:
        abstract = True

    ordering = (
        "resolved",
        "-modified_date",
    )
    list_display_links = ("resolved", "additional_note")
    list_filter = ("resolved",)
    actions = ("mark_issue_resolved",)

    def last_updated_date(self, issue: PersonIssue):
        return issue.modified_date if issue.modified_date else issue.created_date

    def last_updated_by(self, issue: PersonIssue):
        return issue.modified_by if issue.modified_by else issue.created_by

    def save_model(self, request, obj, form, change):
        if not obj.pk:
            obj.created_by = request.user
        obj.modified_by = request.user
        obj.modified_date = datetime.now()
        if "resolved" in form.changed_data and obj.resolved:
            obj.resolved_by = request.user
            obj.resolved_date = datetime.now()
        super().save_model(request, obj, form, change)

    @admin.action(description="Mark issue resolved")
    def mark_issue_resolved(self, request, queryset):
        queryset.update(resolved=True)


class PersonIssueAdmin(IssueAdmin):
    form = PersonIssueAdminForm

    list_display = (
        "resolved",
        "additional_note",
        "person_list_display",
        "resolved_note",
        "resolved_by",
        "resolved_date",
        "last_updated_by",
        "last_updated_date",
        "created_date",
        "created_by",
    )

    search_fields = (
        "person__last_name",
        "person__first_name",
        "person__inmate_number",
        "person__id",
    )

    def person_list_display(self, issue: PersonIssue):
        link = reverse("admin:app_person_change", kwargs={"object_id": issue.person.id})
        return format_html("<a href={}>{}</a>", link, issue.person.__str__())

    setattr(person_list_display, "short_description", "Person")


class LetterIssueAdmin(IssueAdmin):
    form = LetterIssueAdminForm

    list_display = (
        "resolved",
        "issue",
        "return_type",
        "letter_list_display",
        "additional_note",
        "resolved_note",
        "resolved_by",
        "resolved_date",
        "last_updated_by",
        "last_updated_date",
        "created_date",
        "created_by",
    )
    list_display_links = ("resolved", "issue", "additional_note")
    list_filter = (
        "return_type",
        "resolved",
    )
    search_fields = (
        "letter__id",
        "letter__person__first_name",
        "letter__person__last_name",
        "letter__person__inmate_number",
        "letter__postmark_date",
    )

    def letter_list_display(self, issue: LetterIssue):
        link = reverse("admin:app_letter_change", kwargs={"object_id": issue.letter.id})
        return format_html("<a href={}>{}</a>", link, issue.letter.__str__())

    setattr(letter_list_display, "short_description", "Letter")

    def save_model(self, request, obj, form, change):
        """
        Capture original fulfillment info (date and prison) in
        LetterIssue.orig_fulfilled_date and LetterIssue.orig_prison_sent_to
        if issue type is RETURNED_PACKAGE.
        """
        issue_type = form.cleaned_data.get("issue")
        if issue_type == LetterIssue.IssueTypes.RETURNED_PACKAGE:
            if change:
                if obj.orig_fulfilled_date and obj.orig_prison_sent_to:
                    super().save_model(request, obj, form, change)
            letter = form.cleaned_data.get("letter")
            if not obj.orig_fulfilled_date:
                obj.orig_fulfilled_date = letter.fulfilled_date
            if not obj.orig_prison_sent_to:
                obj.orig_prison_sent_to = letter.prison_sent_to
            obj.save()
        super().save_model(request, obj, form, change)


class IssueInline(admin.TabularInline):
    class Meta:
        abstract = True

    verbose_name = "Issue"
    can_delete = False
    min_num = 0
    extra = 0
    show_change_link = True
    can_delete = False

    formfield_overrides = {
        models.TextField: {"widget": forms.Textarea(attrs={"rows": 4, "cols": 40})},
    }


class PersonIssueInline(IssueInline):
    model = PersonIssue

    fields = ("issue", "additional_note", "resolved", "resolved_note")


class LetterIssueInline(IssueInline):
    model = LetterIssue

    fields = ("issue", "return_type", "additional_note", "resolved", "resolved_note")

    def formfield_for_choice_field(self, db_field, request, **kwargs):
        if db_field.name == "issue":
            kwargs["choices"] = [("", "-----"), *LetterIssue.IssueTypes.choices]
        if db_field.name == "return_type":
            kwargs["choices"] = [("", "-----"), *LetterIssue.ReturnTypes.choices]
        return super().formfield_for_choice_field(db_field, request, **kwargs)
