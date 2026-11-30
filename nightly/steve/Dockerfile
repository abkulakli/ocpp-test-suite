# SteVe (OCPP 1.6J central system), from a pinned upstream commit.
#
# Upstream publishes no image. Its build generates the data access code from a live database
# schema, so the build cannot run here: the image only holds the source, and the container
# builds and starts SteVe once MariaDB is healthy (see docker-compose.yml).
#
# Source: the steve-3.15.0 tag, commit d0c41872bdbbd9d8d6c46f13f5ae66387371996d.
# Needs BuildKit (the default in current Docker) for the ADD from a git URL.
FROM eclipse-temurin:25-jdk@sha256:ce2ef9d2d67a68de5e196d4de9d743327c44a10b57fe02ec39f572c652cacfd3

ENV LANG=C.UTF-8 LC_ALL=C.UTF-8
ADD https://github.com/steve-community/steve.git#d0c41872bdbbd9d8d6c46f13f5ae66387371996d /code
WORKDIR /code
RUN chmod +x mvnw
EXPOSE 8180

# The database host is the compose service "mariadb" (application-docker.properties).
CMD ["sh", "-c", "./mvnw -B -q clean package -Pdocker,mariadb && exec java -XX:MaxRAMPercentage=70 -jar target/steve.war"]
