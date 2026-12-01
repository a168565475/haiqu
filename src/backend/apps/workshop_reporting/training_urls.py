from django.urls import path

from .training_views import OpenTrainingView, PreviewTrainingView, TrainingManageView, TrainingProgressView, TrainingView

urlpatterns = [
    path("", TrainingView.as_view(), name="workshop-training"),
    path("open/", OpenTrainingView.as_view(), name="open-workshop-training"),
    path("preview/", PreviewTrainingView.as_view(), name="preview-workshop-training"),
    path("progress/", TrainingProgressView.as_view(), name="workshop-training-progress"),
    path("manage/", TrainingManageView.as_view(), name="manage-workshop-training"),
]
