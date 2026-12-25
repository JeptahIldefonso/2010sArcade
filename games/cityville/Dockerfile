FROM mcr.microsoft.com/dotnet/sdk:10.0 AS build
WORKDIR /src

COPY games/cityville/CityVille.Arcade.Host/CityVille.Arcade.Host.csproj games/cityville/CityVille.Arcade.Host/
RUN dotnet restore games/cityville/CityVille.Arcade.Host/CityVille.Arcade.Host.csproj

COPY games/cityville/CityVille.Arcade.Host/ games/cityville/CityVille.Arcade.Host/
RUN dotnet publish games/cityville/CityVille.Arcade.Host/CityVille.Arcade.Host.csproj \
    -c Release \
    -o /app/publish \
    --no-restore

FROM mcr.microsoft.com/dotnet/aspnet:10.0 AS runtime
WORKDIR /app

COPY --from=build /app/publish .

ENV ASPNETCORE_URLS=http://0.0.0.0:5059 \
    HOST=0.0.0.0 \
    PORT=5059

USER app

EXPOSE 5059

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["dotnet", "CityVille.Arcade.Host.dll", "--healthcheck"]

ENTRYPOINT ["dotnet", "CityVille.Arcade.Host.dll"]
