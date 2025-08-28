import { IsString, IsUrl, IsOptional, IsUUID } from 'class-validator';
import { ApiProperty } from '@nestjs/swagger';

export class CreateProjectDto {
    @ApiProperty({
        description: 'Project name',
        example: 'legacy-app'
    })
    @IsString()
    name: string;

    @ApiProperty({
        description: 'Repository URL',
        example: 'https://github.com/org/legacy-app'
    })
    @IsUrl()
    repoUrl: string;

    @ApiProperty({
        description: 'Default branch name',
        example: 'main',
        default: 'main'
    })
    @IsOptional()
    @IsString()
    defaultBranch?: string = 'main';
}

export class ApplyCodemodsDto {
    @ApiProperty({
        description: 'Snapshot ID to apply codemods to',
        example: '123e4567-e89b-12d3-a456-426614174000'
    })
    @IsUUID()
    snapshotId: string;

    @ApiProperty({
        description: 'List of codemod rules to apply',
        example: ['print_statement', 'iteritems_to_items', 'urllib2_to_requests'],
        type: [String]
    })
    @IsString({ each: true })
    rules: string[];

    @ApiProperty({
        description: 'File patterns to include',
        example: ['**/*.py', 'src/**/*.js'],
        type: [String],
        default: ['**/*']
    })
    @IsOptional()
    @IsString({ each: true })
    scope?: string[] = ['**/*'];

    @ApiProperty({
        description: 'Run transformations in parallel',
        example: true,
        default: true
    })
    @IsOptional()
    parallel?: boolean = true;

    @ApiProperty({
        description: 'Maximum number of parallel workers',
        example: 4,
        default: 4
    })
    @IsOptional()
    maxWorkers?: number = 4;

    @ApiProperty({
        description: 'Create a new branch for changes',
        example: true,
        default: true
    })
    @IsOptional()
    createBranch?: boolean = true;

    @ApiProperty({
        description: 'Name for the new branch',
        example: 'migration/py3-fixes',
        required: false
    })
    @IsOptional()
    @IsString()
    branchName?: string;
}
