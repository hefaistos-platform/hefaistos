"""Manage monthly report subscriptions only when user eligibility changes."""
from django.db.models.signals import pre_save, post_save
from django.dispatch import receiver

ELIGIBLE = ('ADMIN', 'REVIEWER')


@receiver(pre_save, sender='identity.CustomUser')
def remember_mailing_list_eligibility(sender, instance, raw=False, **kwargs):
    if not raw and instance.pk:
        instance._old_report_role = sender.objects.filter(pk=instance.pk).values_list('role', flat=True).first()


@receiver(post_save, sender='identity.CustomUser')
def auto_subscribe_to_mailing_list(sender, instance, created, raw=False, **kwargs):
    from django.utils import timezone
    from .models import ReportMailingList

    if raw:
        return
    role = getattr(instance, 'role', '')
    org = getattr(instance, 'organization', None)
    if not org or role not in ELIGIBLE:
        ReportMailingList.objects.filter(user=instance, is_subscribed=True).update(
            is_subscribed=False, unsubscribed_at=timezone.now(), removed_by=None)
        return
    entry, new = ReportMailingList.objects.get_or_create(
        user=instance, defaults={'organization': org, 'is_subscribed': True})
    if not new and (entry.organization_id != org.pk or (
        not entry.is_subscribed and getattr(instance, '_old_report_role', role) not in ELIGIBLE
    )):
        entry.organization = org
        entry.is_subscribed = True
        entry.unsubscribed_at = None
        entry.removed_by = None
        entry.save(update_fields=['organization', 'is_subscribed', 'unsubscribed_at', 'removed_by'])
