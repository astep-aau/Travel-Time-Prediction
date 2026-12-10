FROM mcr.microsoft.com/dotnet/sdk:10.0 AS build

WORKDIR /src
COPY TravelTime.Api/TravelTime.Api.csproj TravelTime.Api/
COPY TravelTime.PathFinding/TravelTime.PathFinding.csproj TravelTime.PathFinding/
RUN dotnet restore TravelTime.Api/TravelTime.Api.csproj

COPY . .
RUN dotnet publish TravelTime.Api/TravelTime.Api.csproj \
    --configuration Release \
    --output /app/publish \
    --no-restore

FROM mcr.microsoft.com/dotnet/aspnet:10.0
WORKDIR /app
COPY --from=build /app/publish .

ENV ASPNETCORE_URLS=http://+:8000
EXPOSE 8000

ENTRYPOINT ["dotnet", "TravelTime.Api.dll"]
