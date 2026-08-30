param(
    [string]$AwsProfile = "p036-staging",
    [string]$AwsRegion = "ap-southeast-1",
    [string]$InstanceId = "i-031946b63fded543b",
    [string]$BackendUrl = "https://api.smartcharging.me",
    [switch]$ResumeAfterReservation
)

$ErrorActionPreference = "Stop"
if ($AwsProfile -ne "p036-staging") {
    throw "M15 cross-role validation is restricted to p036-staging"
}

$operatorEmail = "m15.operator.$([DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds())@example.com"
$operatorPassword = "M15-$([Guid]::NewGuid().ToString('N'))-aA!"
$registerBody = @{
    email = $operatorEmail
    full_name = "Điều hành viên M15"
    password = $operatorPassword
} | ConvertTo-Json -Compress

$null = Invoke-RestMethod `
    -Method Post `
    -Uri "$BackendUrl/api/v1/auth/register" `
    -ContentType "application/json" `
    -Body $registerBody

$pythonCode = @'
import asyncio, os
from src.core.database import AsyncSessionLocal
from src.core.security import hash_password
from src.db.models.user import UserRole
from src.repositories.user import UserRepository
from src.schemas.user import UserAdminUpdate
from src.services.user import UserService

async def main():
    async with AsyncSessionLocal() as session:
        async with session.begin():
            user = await UserRepository(session).get_by_email(os.environ["M15_OPERATOR_EMAIL"])
            assert user is not None
            updated = await UserService(session, hash_password).admin_update(
                user.id,
                UserAdminUpdate(role=UserRole.OPERATOR),
            )
            assert updated.role is UserRole.OPERATOR
    async with AsyncSessionLocal() as verification_session:
        persisted = await UserRepository(verification_session).get_by_email(
            os.environ["M15_OPERATOR_EMAIL"]
        )
        assert persisted is not None and persisted.role is UserRole.OPERATOR

asyncio.run(main())
print("operator_role_ready=True")
'@
$encodedPython = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes($pythonCode))
$remoteCommand = "docker exec -e M15_OPERATOR_EMAIL=$operatorEmail smartcharging-backend python -c `"import base64; exec(base64.b64decode('$encodedPython'))`""
$inputObject = @{
    DocumentName = "AWS-RunShellScript"
    InstanceIds = @($InstanceId)
    Comment = "M15 promote registered demo user via UserService"
    Parameters = @{ commands = @($remoteCommand) }
}
$tempPath = Join-Path ([IO.Path]::GetTempPath()) "m15-promote-$([Guid]::NewGuid().ToString('N')).json"

try {
    [IO.File]::WriteAllText(
        $tempPath,
        ($inputObject | ConvertTo-Json -Depth 6 -Compress),
        [Text.UTF8Encoding]::new($false)
    )
    $commandId = aws ssm send-command `
        --profile $AwsProfile `
        --region $AwsRegion `
        --cli-input-json "file://$($tempPath.Replace('\', '/'))" `
        --query "Command.CommandId" `
        --output text
    aws ssm wait command-executed `
        --profile $AwsProfile `
        --region $AwsRegion `
        --command-id $commandId `
        --instance-id $InstanceId
    $status = aws ssm get-command-invocation `
        --profile $AwsProfile `
        --region $AwsRegion `
        --command-id $commandId `
        --instance-id $InstanceId `
        --query "Status" `
        --output text
    if ($status -ne "Success") {
        throw "Operator role command failed"
    }
    $safeOutput = aws ssm get-command-invocation `
        --profile $AwsProfile `
        --region $AwsRegion `
        --command-id $commandId `
        --instance-id $InstanceId `
        --query "StandardOutputContent" `
        --output text
    if ($safeOutput -notmatch "operator_role_ready=True") {
        throw "Operator role evidence missing"
    }
    Write-Output "operator_role_ready=True"

    if ($ResumeAfterReservation -and (-not $env:M15_DRIVER_EMAIL -or -not $env:M15_DRIVER_PASSWORD)) {
        throw "Resume requires ephemeral Driver credentials in the current process"
    }
    $env:M15_OPERATOR_EMAIL = $operatorEmail
    $env:M15_OPERATOR_PASSWORD = $operatorPassword
    if ($ResumeAfterReservation) {
        $env:M15_CROSS_ROLE_RESUME = "1"
    }
    else {
        $env:M15_CROSS_ROLE_LIVE = "1"
    }
    $env:BACKEND_INTERNAL_URL = $BackendUrl
    Push-Location (Join-Path $PSScriptRoot "..\frontend")
    try {
        $spec = if ($ResumeAfterReservation) {
            "e2e/m15-live-cross-role-resume.spec.js"
        }
        else {
            "e2e/m15-live-cross-role.spec.js"
        }
        npm.cmd run test:e2e -- --project=desktop-chromium $spec
        if ($LASTEXITCODE -ne 0) {
            throw "Live cross-role Playwright failed with exit code $LASTEXITCODE"
        }
    }
    finally {
        Pop-Location
    }
}
finally {
    Remove-Item -LiteralPath $tempPath -Force -ErrorAction SilentlyContinue
    Remove-Item Env:M15_OPERATOR_EMAIL -ErrorAction SilentlyContinue
    Remove-Item Env:M15_OPERATOR_PASSWORD -ErrorAction SilentlyContinue
    Remove-Item Env:M15_CROSS_ROLE_LIVE -ErrorAction SilentlyContinue
    Remove-Item Env:M15_CROSS_ROLE_RESUME -ErrorAction SilentlyContinue
}
