from django.db.models import Count
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.authentication import SessionAuthentication, TokenAuthentication
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from forum.models import Answer, Question
from forum.permission import IsAuthorOrReadOnly, IsNotAuthorForUpvote
from forum.serializer import AnswerSerializer, QuestionSerializer


class CsrfExemptSessionAuthentication(SessionAuthentication):
    def enforce_csrf(self, request):
        return

@api_view(["GET", "HEAD", "POST"])
@authentication_classes([TokenAuthentication, CsrfExemptSessionAuthentication])
@permission_classes([IsAuthorOrReadOnly])
def question_list(request):
    if request.method in ("GET", "HEAD"):
        questions = (
            Question.objects
            .select_related("author", "author__profile")
            .annotate(num_answers=Count("answers", distinct=True))
            .order_by("-created_at")
        )

        title_query = request.query_params.get("title", "").strip()
        if title_query:
            questions = questions.filter(title__icontains=title_query)

        serializer = QuestionSerializer(
            questions, many=True, context={"request": request}
        )
        return Response({"results": serializer.data})

    serializer = QuestionSerializer(data=request.data, context={"request": request})
    serializer.is_valid(raise_exception=True)
    serializer.save(author=request.user)
    return Response(serializer.data, status=status.HTTP_201_CREATED)

@api_view(["GET", "HEAD", "POST", "PATCH"])
@authentication_classes([TokenAuthentication, CsrfExemptSessionAuthentication])
@permission_classes([IsAuthorOrReadOnly])
def answer_list(request, pk):
    question = get_object_or_404(
        Question.objects.select_related("author", "author__profile"), pk=pk
    )

    if request.method in ("GET", "HEAD"):
        answers = (
            question.answers
            .select_related(
                "author",
                "author__profile",
                "question",
                "question__author",
                "question__author__profile",
            )
            .prefetch_related("upvotes")
            .order_by("-created_at")
        )
        serializer = AnswerSerializer(
            answers, many=True, context={"request": request}
        )
        return Response({"results": serializer.data})

    if request.method == "PATCH":
        answer_id = request.data.get("answer_id")
        if not answer_id:
            return Response(
                {"error": "answer_id wajib disertakan untuk mengubah komentar."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        answer = get_object_or_404(
            Answer.objects.select_related(
                "author",
                "author__profile",
                "question",
                "question__author",
                "question__author__profile",
            ),
            pk=answer_id,
            question=question,
        )

        if answer.author != request.user:
            return Response(
                {"error": "Anda tidak memiliki izin untuk mengubah komentar ini."},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = AnswerSerializer(
            answer,
            data=request.data,
            partial=True,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    serializer = AnswerSerializer(data=request.data, context={"request": request})
    serializer.is_valid(raise_exception=True)
    serializer.save(author=request.user, question=question)
    return Response(serializer.data, status=status.HTTP_201_CREATED)


@api_view(["POST"])
@authentication_classes([TokenAuthentication, CsrfExemptSessionAuthentication])
@permission_classes([IsNotAuthorForUpvote])
def upvote_answer(request, pk):
    answer = get_object_or_404(
        Answer.objects.select_related("author", "author__profile"), pk=pk
    )

    if answer.author == request.user:
        return Response(
            {"error": "Self-vote not allowed"}, status=status.HTTP_403_FORBIDDEN
        )

    if request.user in answer.upvotes.all():
        answer.upvotes.remove(request.user)
        is_upvoted = False
        point_delta = -1
    else:
        answer.upvotes.add(request.user)
        is_upvoted = True
        point_delta = 1

    if hasattr(answer.author, "profile"):
        profile = answer.author.profile
        profile.pedia_points = max(0, profile.pedia_points + point_delta)
        profile.save()

    return Response(
        {
            "status": "success",
            "is_upvoted": is_upvoted,
            "upvote_count": answer.upvotes.count(),
            "upvoted_by_names": ", ".join(u.username for u in answer.upvotes.all()),
        },
        status=status.HTTP_200_OK,
    )


@api_view(["DELETE", "POST"])
@authentication_classes([TokenAuthentication, CsrfExemptSessionAuthentication])
@permission_classes([IsAuthenticated])
def delete_answer(request, pk):
    answer = get_object_or_404(
        Answer.objects.select_related("author", "author__profile"), pk=pk
    )
    question = answer.question

    if answer.author != request.user:
        return Response(
            {"error": "User has no authority to delete"},
            status=status.HTTP_403_FORBIDDEN,
        )

    answer.delete()
    return Response(
        {"status": "success", "total_answers": question.answers.count()},
        status=status.HTTP_200_OK,
    )


@api_view(["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"])
@authentication_classes([TokenAuthentication, CsrfExemptSessionAuthentication])
@permission_classes([IsAuthorOrReadOnly])
def question_detail(request, pk):
    question = get_object_or_404(
        Question.objects.select_related("author", "author__profile"), pk=pk
    )

    if request.method in ("GET", "HEAD"):
        serializer = QuestionSerializer(question, context={"request": request})
        return Response(serializer.data)

    if question.author != request.user:
        return Response(
            {
                "error": "Anda tidak memiliki izin untuk mengubah atau menghapus pertanyaan ini."
            },
            status=status.HTTP_403_FORBIDDEN,
        )

    if request.method == "DELETE" or request.data.get("_method") == "DELETE":
        question.delete()
        return Response(
            {"status": "success", "message": "Pertanyaan berhasil dihapus."},
            status=status.HTTP_200_OK,
        )

    serializer = QuestionSerializer(
        question,
        data=request.data,
        partial=(request.method in ("PATCH", "POST")),
        context={"request": request},
    )
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response(serializer.data, status=status.HTTP_200_OK)