IF DB_ID(N'VatTuNghienCuu') IS NULL
    CREATE DATABASE VatTuNghienCuu;
GO
USE VatTuNghienCuu;
GO
IF OBJECT_ID(N'dbo.ResearchDatasets', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.ResearchDatasets (
        Id varchar(64) NOT NULL PRIMARY KEY,
        DemandCsv nvarchar(max) NOT NULL,
        LotsCsv nvarchar(max) NOT NULL,
        ItemCount int NOT NULL CHECK (ItemCount > 0),
        WeekCount int NOT NULL CHECK (WeekCount > 0),
        CreatedUtc datetime2 NOT NULL DEFAULT SYSUTCDATETIME()
    );
END;
GO

IF OBJECT_ID(N'dbo.ResearchDatasetEdits', N'U') IS NULL
CREATE TABLE dbo.ResearchDatasetEdits (
    EditId bigint IDENTITY PRIMARY KEY,
    SourceId varchar(64) NOT NULL REFERENCES dbo.ResearchDatasets(Id),
    ResultId varchar(64) NOT NULL REFERENCES dbo.ResearchDatasets(Id),
    Editor nvarchar(128) NOT NULL,
    Note nvarchar(1000) NOT NULL,
    CreatedUtc datetime2 NOT NULL DEFAULT SYSUTCDATETIME()
);
GO

IF OBJECT_ID(N'dbo.ResearchRuns', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.ResearchRuns (
        RunId char(64) NOT NULL PRIMARY KEY,
        ReportJson nvarchar(max) NOT NULL CHECK (ISJSON(ReportJson) = 1),
        CreatedUtc datetime2 NOT NULL DEFAULT SYSUTCDATETIME()
    );
END;
GO
