FROM python:3.12

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /code

COPY requirements.txt /code/
RUN pip install --upgrade pip && pip install -r requirements.txt
RUN rm -rf /root/.cache/pip/ \
    && groupadd --gid 1000 app \
    && useradd --uid 1000 --gid app --home-dir /home/app --create-home app

COPY --chown=app:app . /code/

USER app
CMD ["gunicorn", "project.wsgi:application", "--bind=0.0.0.0:8000", "--access-logfile=-", "--error-logfile=-"]
