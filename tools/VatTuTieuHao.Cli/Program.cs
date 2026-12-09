using System.Net.Http.Json;
using System.Text;
using System.Text.Json;

Console.OutputEncoding = Encoding.UTF8;
var address = args.ElementAtOrDefault(0) ?? "http://127.0.0.1:8088";
var dataset = args.ElementAtOrDefault(1) ?? "demo";
if (args.Length > 2 || !Uri.TryCreate(address.TrimEnd('/') + "/", UriKind.Absolute, out var baseUri)
    || (baseUri.Scheme != Uri.UriSchemeHttp && baseUri.Scheme != Uri.UriSchemeHttps))
{
    Console.Error.WriteLine("Cách dùng: VatTuTieuHao.Cli [URL API] [mã bộ dữ liệu]");
    return 2;
}

using var client = new HttpClient { BaseAddress = baseUri, Timeout = TimeSpan.FromSeconds(60) };
try
{
    using var response = await client.PostAsJsonAsync(
        $"api/{Uri.EscapeDataString(dataset)}/overview", new Dictionary<string, object>());
    response.EnsureSuccessStatusCode();
    var report = await response.Content.ReadFromJsonAsync<Overview>();
    if (report is null)
    {
        Console.Error.WriteLine("API trả về báo cáo trống.");
        return 1;
    }

    Console.WriteLine($"Dự báo vật tư tiêu hao · Tổng quan kho · Dữ liệu đến {report.End}");
    foreach (var item in report.Items)
    {
        Console.WriteLine(
            $"{item.Code} · {item.Name} | Tồn {item.Available:N0} | Dự báo {item.Prediction:N1} | "
            + $"Lô cận/quá hạn {item.Alerts} | Giá trị tồn dư {item.Loss:N0} ₫");
    }
    return 0;
}
catch (Exception error) when (error is HttpRequestException or TaskCanceledException or JsonException)
{
    Console.Error.WriteLine($"Không đọc được báo cáo tổng quan kho: {error.Message}");
    return 1;
}

record Overview(string End, Item[] Items);
record Item(string Code, string Name, long Available, double Prediction, int Alerts, double Loss);
