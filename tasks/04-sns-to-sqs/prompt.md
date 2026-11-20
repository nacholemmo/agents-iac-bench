Create an SNS topic called `alerts`. Every message published to it must also end up in an SQS queue called `alerts-inbox`, so a worker can process the alerts at its own pace.
