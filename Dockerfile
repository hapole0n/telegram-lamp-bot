FROM python:3.13-slim
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src src
RUN pip install --no-cache-dir . && useradd --create-home bot && mkdir /state && chown bot /state && chmod 700 /state
USER bot
ENV PYTHONUNBUFFERED=1
VOLUME /state
EXPOSE 8095
ENTRYPOINT ["lampbot"]
CMD ["run", "--state", "/state", "--host", "0.0.0.0"]
